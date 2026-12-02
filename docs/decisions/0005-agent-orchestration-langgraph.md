# 0005. Agent orchestration: a LangGraph supervisor with specialist agents and human approval

- **Status:** Accepted
- **Date:** 2026-12-01

## Context

The point of SupplySense is not another order-to-cash screen set but AI agents that work across the supply chain:
chasing overdue customers, resolving matching exceptions, restocking, handling new orders. One general assistant
with every tool chooses badly as the tool list grows, mixes areas, and cannot show clearly who did what. Agents also
must never change money or orders on their own: a person must approve each change, possibly minutes later, and the
run must survive a restart while it waits.

Example: "Bean Brothers billed us for 10 bags but only 8 arrived." The Payables agent checks the three-way match,
proposes a dispute for 2 bags, waits for Anna (AP) to approve, then raises it and reports back.

## Options considered

| | A. LangGraph supervisor + specialists | B. One agent with all tools (what we had) | C. Hand-written loop per agent |
| --- | --- | --- | --- |
| Tool choice | Each agent sees only its area's tools | One long tool list | Each agent sees only its tools |
| Waiting for a person | Built in: `interrupt()` pauses, a checkpointer saves the run, `Command(resume=...)` continues | We build pause/resume ourselves | We build pause/resume ourselves |
| Survives a restart | Yes (Postgres checkpointer) | No | Only if we build it |
| Trace of who did what | Natural: one node per step | Flat list of tool calls | We build it |
| Model providers | Any LangChain chat model (Ollama, Bedrock, Anthropic, OpenAI) | Our own adapters | Our own adapters |
| Cost | A framework dependency to learn and keep updated | Least code | Most code |

## Decision

Option A. A supervisor (no data access of its own) delegates tasks to specialist agents (Collections, Payables,
Procurement, Sales). Specialists work in their own message list and return a report. Every action calls
`interrupt()`; the person approves or rejects in the web app; only then does the action run, through the core API,
with the approving person's token. Conversations are kept by LangGraph's Postgres checkpointer in a separate
`agents` database.

## Consequences

- Least privilege twice: each agent only has its area's tools, and the core API still checks the person's roles and
  row-level security on every call. The agents service never touches the business database.
- Tokens are never stored in checkpoints: the graph is built per request with the current person's token.
- An approved action runs exactly once: the action node first collects every approval (interrupts), and only then
  makes changes, so re-running the node on resume repeats nothing.
- Local Qwen works for simple questions; multi-step orchestration works much better with a cloud model, so cloud
  models (Bedrock first) are recommended when the company owner opts in, with automatic fallback to the local model.
- Workflows run on a schedule with nobody signed in. The core API accepts the agents' shared secret as a read-only
  member ("viewer"), so a workflow can read but never change; its proposed actions wait in an approvals inbox and run
  with the approving person's token. The Agent Studio page shows the inbox, the workflows and every run's trace.
