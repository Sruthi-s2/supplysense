"""SupplySense agents service: a LangGraph supervisor with specialist agents (ADR 0004, ADR 0005).

    POST /runs                 {"company", "message", "thread_id"?}  ask (a new conversation, or continue one)
    POST /runs/{id}/resume     {"company", "approved": true|false}   decide on the action the agents are waiting on
    GET  /health

Both return {"thread_id", "status": "done"|"waiting", "answer", "approval", "steps", "sources", "model"}.

Reached only through the gateway (/agents/...), which adds the person's access token. Company data is only ever
read and changed through the core API with that token, so every role and limit applies as if the person clicked.
"""

from __future__ import annotations

import logging
import time
from typing import Callable

import httpx2
from fastapi import FastAPI, Header, HTTPException
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import BaseModel, Field

from app import graph as orchestration
from app.config import Settings, settings as default_settings
from app.core_api import CoreApi, CoreApiError
from app.models import CLOUD_NAMES, LOCAL_NAME, Backend, ModelUnavailable, Models, cloud_model, local_model, text_of
from app.rag import HelpIndex
from app.store import Store
from app.tools import Toolbox

log = logging.getLogger("agents")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


class _SkipHealthChecks(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return "/health" not in record.getMessage()


# Docker's health check calls /health every 10 seconds; keep those out of the log.
logging.getLogger("uvicorn.access").addFilter(_SkipHealthChecks())
logging.getLogger("httpx2").setLevel(logging.WARNING)  # one line per core API call is too much
logging.getLogger("httpx").setLevel(logging.WARNING)


class RunIn(BaseModel):
    company: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=4000)
    thread_id: str | None = Field(default=None, max_length=36)


class ResumeIn(BaseModel):
    company: str = Field(min_length=1, max_length=100)
    approved: bool


def postgres_checkpointer(url: str):
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    pool = ConnectionPool(url, max_size=10, kwargs={"autocommit": True, "prepare_threshold": 0,
                                                    "row_factory": dict_row}, open=True)
    saver = PostgresSaver(pool)
    saver.setup()  # creates LangGraph's checkpoint tables the first time
    return saver


def create_app(settings: Settings, http: httpx2.Client, store: Store | None = None, checkpointer=None,
               local: Callable | None = None, cloud: Callable | None = None) -> FastAPI:
    app = FastAPI(title="SupplySense agents", docs_url=None, redoc_url=None)
    help_index = HelpIndex()
    if checkpointer is None:
        checkpointer = postgres_checkpointer(settings.database_url) if settings.database_url else InMemorySaver()
    store = store or Store(settings.database_url or "sqlite://")
    make_local = local or (lambda: local_model(settings))
    make_cloud = cloud or (lambda: cloud_model(settings))

    def session(company: str, authorization: str | None):
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "Not signed in")
        api = CoreApi(http, settings.core_api_url, authorization.removeprefix("Bearer "), company)
        try:
            # Both calls also check the person may use this company at all (401 / 403 / 404 come back as is).
            me, ai = api.get("/me"), api.get("/ai-settings")
        except CoreApiError as error:
            raise HTTPException(error.status, error.detail)
        local_backend = Backend(LOCAL_NAME, make_local())
        models = Models(local_backend)
        if ai["use_cloud"]:
            try:
                models = Models(Backend(CLOUD_NAMES[settings.cloud_provider], make_cloud()), fallback=local_backend)
            except ModelUnavailable as error:  # e.g. no key: say so in the log and work locally
                log.warning("cloud model not set up, using the local model: %s", error)
        toolbox = Toolbox(api, help_index)
        graph = orchestration.build(models, toolbox, me["company"]["name"], me["company"]["roles"], checkpointer,
                                    settings.max_agent_steps, settings.max_delegations)
        return me, models, toolbox, graph

    def run(graph, models: Models, toolbox: Toolbox, thread_id: str, payload, me: dict, company: str) -> dict:
        config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 60}
        before = len(graph.get_state(config).values.get("steps", []))
        started = time.monotonic()
        try:
            result = graph.invoke(payload, config)
        except ModelUnavailable as error:
            log.warning("model unavailable company=%s: %s", company, error)
            detail = "The AI model is not available right now"
            detail += f" ({error})" if "ollama pull" in str(error) else " (is Ollama running?)"
            raise HTTPException(503, detail)
        pending = result.get("__interrupt__") or []
        steps = result.get("steps", [])[before:]
        status = "waiting" if pending else "done"
        store.set_status(thread_id, status)
        answer = None
        if not pending:
            last = result["messages"][-1]
            answer = text_of(last) if isinstance(last, AIMessage) else ""
            answer = answer or "I could not find an answer to that. Try asking in other words."
        # Audit line: who, which model, which agents and tools. Questions and answers are not logged.
        log.info("run company=%s user=%s thread=%s model=%s status=%s steps=%s seconds=%.1f", company,
                 me["user"]["id"], thread_id, models.used, status,
                 "|".join(f"{s['agent']}:{s['kind']}" for s in steps) or "-", time.monotonic() - started)
        return {
            "thread_id": thread_id, "status": status, "answer": answer,
            "approval": {"id": pending[0].id, **pending[0].value} if pending else None,
            "steps": steps, "sources": toolbox.sources, "model": models.used,
        }

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "agents"}

    @app.post("/runs")
    def start(data: RunIn, authorization: str | None = Header(default=None)):
        me, models, toolbox, graph = session(data.company, authorization)
        user_id = me["user"]["id"]
        if data.thread_id:
            thread = store.thread(data.thread_id, data.company, user_id)
            if thread is None:
                raise HTTPException(404, "Conversation not found")
            if thread["status"] == "waiting":
                raise HTTPException(409, "Approve or reject the waiting action first")
            thread_id = data.thread_id
        else:
            thread_id = store.new_thread(data.company, user_id, data.message)
        payload = {"messages": [HumanMessage(data.message)], "delegations": 0}
        return run(graph, models, toolbox, thread_id, payload, me, data.company)

    @app.post("/runs/{thread_id}/resume")
    def resume(thread_id: str, data: ResumeIn, authorization: str | None = Header(default=None)):
        me, models, toolbox, graph = session(data.company, authorization)
        thread = store.thread(thread_id, data.company, me["user"]["id"])
        if thread is None:
            raise HTTPException(404, "Conversation not found")
        if thread["status"] != "waiting":
            raise HTTPException(409, "Nothing is waiting for approval")
        return run(graph, models, toolbox, thread_id, Command(resume={"approved": data.approved}), me, data.company)

    return app


app = create_app(default_settings, httpx2.Client())
