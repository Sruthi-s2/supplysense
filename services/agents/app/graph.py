"""The orchestration graph (LangGraph).

    question ─▶ supervisor ──delegate──▶ specialist ◀──▶ act (tools; actions pause for a person's approval)
                    ▲                        │
                    └──────── report ◀───────┘
                    │
                    └──▶ answer (END)

- The supervisor talks to the person and chooses specialists; it never sees company data directly.
- A specialist works in its own scratch list ("work"), so its tool calls stay private; only its final report goes
  back to the supervisor (as the result of the supervisor's delegate call).
- An action calls LangGraph's interrupt(): the run stops and is saved (checkpointer). When a person approves or
  rejects, the run resumes at the same spot and the action runs (or not) with that person's token.
- "steps" is the trace shown in the web app: who did what, in order.
"""

from __future__ import annotations

import json
import operator
import uuid
from datetime import date
from typing import Annotated, TypedDict

from langchain_core.messages import (AIMessage, BaseMessage, HumanMessage, RemoveMessage, SystemMessage,
                                     ToolMessage)
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import REMOVE_ALL_MESSAGES, add_messages
from langgraph.types import Command, interrupt

from app.agents import DELEGATE, SPECIALISTS, SUPERVISOR, COMMON, specialists_text
from app.models import Models, text_of
from app.tools import ACTIONS, SEARCH_HELP, Toolbox, ToolFailed


class State(TypedDict, total=False):
    messages: Annotated[list[BaseMessage], add_messages]  # the conversation with the supervisor
    work: Annotated[list[BaseMessage], add_messages]      # the current specialist's own messages
    agent: str | None
    task_call_id: str | None
    agent_turns: int
    delegations: int
    direct: str | None  # the person chose to talk to one specialist directly (no supervisor in between)
    steps: Annotated[list[dict], operator.add]


def _short(arguments: dict) -> str:
    return ", ".join(f"{k}={v}" for k, v in (arguments or {}).items())[:200]


def build(models: Models, toolbox: Toolbox, company: str, roles: list[str], checkpointer,
          max_agent_steps: int = 6, max_delegations: int = 4):
    context = {"company": company, "roles": ", ".join(roles) or "none", "today": date.today().isoformat()}

    def supervisor(state: State):
        direct = state.get("direct")
        if direct in SPECIALISTS and isinstance(state["messages"][-1], HumanMessage):
            # Direct chat: the question goes straight to the chosen specialist, without asking the model to route.
            question = state["messages"][-1].content
            call_id = f"direct-{uuid.uuid4().hex[:12]}"
            handover = AIMessage(content="", name="supervisor", tool_calls=[
                {"name": "delegate", "args": {"agent": direct, "task": question}, "id": call_id, "type": "tool_call"}])
            return Command(goto="specialist", update={
                "messages": [handover],
                "work": [RemoveMessage(id=REMOVE_ALL_MESSAGES), HumanMessage(f"The person asks you directly: {question}")],
                "agent": direct, "task_call_id": call_id, "agent_turns": 0,
                "delegations": state.get("delegations", 0) + 1,
                "steps": [{"agent": direct, "kind": "delegate", "detail": f"Asked directly: {question[:200]}"}],
            })
        system = SystemMessage(SUPERVISOR.format(specialists=specialists_text(), **context))
        can_delegate = state.get("delegations", 0) < max_delegations
        reply = models.invoke([system] + state["messages"], [SEARCH_HELP, DELEGATE] if can_delegate else [SEARCH_HELP])
        reply.name = "supervisor"
        update: dict = {"messages": [reply]}
        if not reply.tool_calls:
            update["steps"] = [{"agent": "supervisor", "kind": "answer", "detail": "Answered the person",
                                "model": models.used}]
            return Command(goto=END, update=update)

        results, steps, chosen = [], [], None
        for call in reply.tool_calls:
            if call["name"] == "search_help":
                results.append(ToolMessage(toolbox.read("search_help", call["args"]), tool_call_id=call["id"]))
                steps.append({"agent": "supervisor", "kind": "tool", "detail": f"search_help({_short(call['args'])})"})
            elif call["name"] == "delegate" and chosen is None and call["args"].get("agent") in SPECIALISTS \
                    and can_delegate:
                chosen = call
            else:
                problem = "Unknown agent" if call["name"] == "delegate" and call["args"].get("agent") not in \
                    SPECIALISTS else "Delegate one task at a time; delegate again after this report."
                results.append(ToolMessage(problem, tool_call_id=call["id"]))
        update["messages"] += results
        if chosen is None:
            update["steps"] = steps
            return Command(goto="supervisor", update=update)

        agent, task = chosen["args"]["agent"], str(chosen["args"].get("task", "")).strip()
        question = next((m.content for m in reversed(state["messages"]) if isinstance(m, HumanMessage)), "")
        steps.append({"agent": "supervisor", "kind": "delegate", "detail": f"→ {SPECIALISTS[agent].title}: {task}"})
        update.update({
            "work": [RemoveMessage(id=REMOVE_ALL_MESSAGES),
                     HumanMessage(f"Task: {task}\n\nThe person's question was: {question}")],
            "agent": agent, "task_call_id": chosen["id"], "agent_turns": 0,
            "delegations": state.get("delegations", 0) + 1, "steps": steps,
        })
        return Command(goto="specialist", update=update)

    def specialist(state: State):
        spec = SPECIALISTS[state["agent"]]
        system = SystemMessage(COMMON.format(title=spec.title, **context) + "\n" + spec.instructions)
        last_turn = state.get("agent_turns", 0) + 1 >= max_agent_steps
        reply = models.invoke([system] + state["work"], [] if last_turn else list(spec.tools))
        reply.name = spec.name
        update = {"work": [reply], "agent_turns": state.get("agent_turns", 0) + 1}
        return Command(goto="act" if reply.tool_calls else "report", update=update)

    def act(state: State):
        spec = SPECIALISTS[state["agent"]]
        allowed = {tool["function"]["name"] for tool in spec.tools}
        call_message: AIMessage = state["work"][-1]
        results: dict[str, str] = {}
        steps: list[dict] = []
        approved: list[tuple[str, object]] = []
        # Phase 1: reads, and an approval for each action. interrupt() stops the run here until a person decides;
        # when the run resumes, this node starts again and interrupt() returns the decision. Nothing has been
        # changed yet at this point, so starting again is safe.
        for call in call_message.tool_calls:
            name, arguments = call["name"], call["args"]
            if name not in allowed:
                results[call["id"]] = json.dumps({"error": f"{name} is not one of your tools"})
                continue
            if name not in ACTIONS:
                results[call["id"]] = toolbox.read(name, arguments)
                steps.append({"agent": spec.name, "kind": "tool", "detail": f"{name}({_short(arguments)})"})
                continue
            try:
                proposal = toolbox.prepare(name, arguments)
            except ToolFailed as error:
                results[call["id"]] = json.dumps({"done": False, "error": str(error)})
                steps.append({"agent": spec.name, "kind": "tool", "detail": f"{name}: not possible ({error})"})
                continue
            decision = interrupt({**proposal.card(), "agent": spec.title})
            by = decision.get("by", "a person") if isinstance(decision, dict) else "a person"
            # The audit trail records who decided, in the run's trace (Agent Studio) and the metrics.
            if isinstance(decision, dict) and decision.get("approved"):
                approved.append((call["id"], proposal))
                steps.append({"agent": spec.name, "kind": "approval", "by": by,
                              "detail": f"Approved by {by}: {proposal.summary}"})
            else:
                results[call["id"]] = json.dumps({"done": False, "declined": "The person declined this action."})
                steps.append({"agent": spec.name, "kind": "approval", "by": by,
                              "detail": f"Rejected by {by}: {proposal.summary}"})
        # Phase 2: run the approved actions, with the token of the person who approved them.
        for call_id, proposal in approved:
            results[call_id] = toolbox.execute(proposal)
            steps.append({"agent": spec.name, "kind": "action", "detail": f"{proposal.title}: {results[call_id]}"})
        messages = [ToolMessage(results[c["id"]], tool_call_id=c["id"]) for c in call_message.tool_calls]
        return Command(goto="specialist", update={"work": messages, "steps": steps})

    def report(state: State):
        spec = SPECIALISTS[state["agent"]]
        text = text_of(state["work"][-1]) or "I found nothing to report."
        update = {
            "messages": [ToolMessage(text, tool_call_id=state["task_call_id"], name="delegate")],
            "steps": [{"agent": spec.name, "kind": "report", "detail": text[:300]}],
            "agent": None, "task_call_id": None,
        }
        if state.get("direct") == spec.name:  # direct chat: the specialist's own words are the answer
            update["messages"].append(AIMessage(content=text, name=spec.name))
            return Command(goto=END, update=update)
        return Command(goto="supervisor", update=update)

    graph = StateGraph(State)
    graph.add_node("supervisor", supervisor)
    graph.add_node("specialist", specialist)
    graph.add_node("act", act)
    graph.add_node("report", report)
    graph.add_edge(START, "supervisor")
    return graph.compile(checkpointer=checkpointer)
