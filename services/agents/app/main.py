"""SupplySense agents service: a LangGraph supervisor with specialist agents (ADR 0004, ADR 0005).

Conversations (the "Ask SupplySense" panel):
    POST /runs                      {"company", "message", "thread_id"?}  ask (new conversation, or continue one)
    POST /runs/{id}/resume          {"company", "approved"}               decide on the action a run waits for

Agent Studio (web page):
    GET  /studio/runs?company=&status=      run history (your conversations and all workflow runs); waiting = inbox
    GET  /studio/runs/{id}?company=         one run: conversation, steps (trace), the approval it waits for
    GET  /studio/workflows?company=         the built-in workflows with this company's settings and last run
    PUT  /studio/workflows/{key}?company=   {"enabled", "run_at"}  (owner or admin)
    POST /studio/workflows/{key}/run?company=   run it now (owner or admin)

Document agent:
    POST /documents/read            {"company", "filename", "content_type", "data_base64"}  (AP, owner or admin)
                                    -> a filled-in supplier-invoice draft for the person to check and save

Document inbox (orders and bills by email or upload; nothing is created until a person approves):
    GET  /intake?company=                    drafts the person may handle (by role)
    POST /intake/check-mail?company=         read new mail sent to orders@ / invoices@<company>.<domain>
    POST /intake/upload                      {"company", "kind", "filename", "content_type", "data_base64"}  PDF or Excel
    POST /intake/{id}/approve?company=       create it with the person's own token  ·  POST /intake/{id}/reject
People reach it through the gateway (/agents/...), which adds their access token; company data is only read and
changed through the core API with that token. Scheduled workflows run with nobody signed in: the core API gives
them a read-only identity, so any change they propose waits in the inbox for a person to approve and make it.
"""

from __future__ import annotations

import base64
import binascii
import logging
import os
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Callable
from zoneinfo import ZoneInfo

import httpx2
from fastapi import FastAPI, Header, HTTPException, Query
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import BaseModel, Field

from app import graph as orchestration
from app.agents import SPECIALISTS
from app.config import Settings, settings as default_settings
from app.core_api import CoreApi, CoreApiError
from app.documents import DocumentError, read_invoice, read_with_anthropic, read_with_bedrock
from app import intake as inbox
from app.models import (CLOUD_NAMES, LOCAL_NAME, Backend, ModelUnavailable, Models, bedrock_client, cloud_model,
                        local_model, text_of)
from app.metrics import AGENT_RUN_SECONDS, AGENT_RUNS, AGENT_STEPS, DOCUMENTS, instrument
from app.rag import HelpIndex
from app.store import AGENT_USER, Store
from app.tools import Toolbox
from app.workflows import WORKFLOWS, is_due, message_for, valid_time

log = logging.getLogger("agents")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


class _SkipHealthChecks(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return "/health" not in record.getMessage()


# Docker's health check calls /health every 10 seconds; keep those out of the log.
logging.getLogger("uvicorn.access").addFilter(_SkipHealthChecks())
logging.getLogger("httpx2").setLevel(logging.WARNING)  # one line per core API call is too much
logging.getLogger("httpx").setLevel(logging.WARNING)

MANAGE_ROLES = {"owner", "admin"}


class RunIn(BaseModel):
    company: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=4000)
    thread_id: str | None = Field(default=None, max_length=36)
    agent: str | None = Field(default=None, max_length=30)  # talk to one specialist directly


class ResumeIn(BaseModel):
    company: str = Field(min_length=1, max_length=100)
    approved: bool


class DocumentIn(BaseModel):
    company: str = Field(min_length=1, max_length=100)
    filename: str = Field(default="invoice", max_length=200)
    content_type: str = Field(max_length=100)
    data_base64: str = Field(max_length=7_000_000)  # about 5 MB of file


class IntakeUploadIn(DocumentIn):
    kind: str = Field(max_length=30)  # sales_order | purchase_order | supplier_invoice


class WorkflowIn(BaseModel):
    enabled: bool
    run_at: str = Field(min_length=5, max_length=5, description="HH:MM")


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
               local: Callable | None = None, cloud: Callable | None = None,
               document_reader: Callable | None = None) -> FastAPI:
    help_index = HelpIndex()
    if checkpointer is None:
        checkpointer = postgres_checkpointer(settings.database_url) if settings.database_url else InMemorySaver()
    store = store or Store(settings.database_url or "sqlite://")
    make_local = local or (lambda: local_model(settings))
    make_cloud = cloud or (lambda: cloud_model(settings))
    zone = ZoneInfo(settings.timezone)

    # Building blocks --------------------------------------------------------
    def person(company: str, authorization: str | None):
        """The signed-in person: their core API access, who they are, and the company's AI settings."""
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "Not signed in")
        api = CoreApi(http, settings.core_api_url, authorization.removeprefix("Bearer "), company)
        try:
            # Both calls also check the person may use this company at all (401 / 403 / 404 come back as is).
            me, ai = api.get("/me"), api.get("/ai-settings")
        except CoreApiError as error:
            raise HTTPException(error.status, error.detail)
        return api, me, ai

    def models_for(ai: dict) -> Models:
        local_backend = Backend(LOCAL_NAME, make_local())
        if ai["use_cloud"]:
            try:
                return Models(Backend(CLOUD_NAMES[settings.cloud_provider], make_cloud()), fallback=local_backend)
            except ModelUnavailable as error:  # e.g. no key: say so in the log and work locally
                log.warning("cloud model not set up, using the local model: %s", error)
        return Models(local_backend)

    def graph_for(api: CoreApi, ai: dict, company_name: str, roles: list[str]):
        models, toolbox = models_for(ai), Toolbox(api, help_index)
        graph = orchestration.build(models, toolbox, company_name, roles, checkpointer,
                                    settings.max_agent_steps, settings.max_delegations)
        return graph, models, toolbox

    reader = orchestration.build(None, None, "", [], checkpointer)  # only for reading saved runs

    def execute(graph, models: Models, toolbox: Toolbox, run_id: str, payload, company: str, who: str,
                kind: str = "chat") -> dict:
        config = {"configurable": {"thread_id": run_id}, "recursion_limit": 60}
        before = len(graph.get_state(config).values.get("steps", []))
        started = time.monotonic()
        try:
            result = graph.invoke(payload, config)
        except ModelUnavailable as error:
            AGENT_RUNS.labels(kind, "model_unavailable", models.used).inc()
            log.warning("model unavailable company=%s: %s", company, error)
            detail = "The AI model is not available right now"
            detail += f" ({error})" if "ollama pull" in str(error) else " (is Ollama running?)"
            raise HTTPException(503, detail)
        pending = result.get("__interrupt__") or []
        steps = result.get("steps", [])[before:]
        status = "waiting" if pending else "done"
        store.set_status(run_id, status)
        AGENT_RUNS.labels(kind, status, models.used).inc()
        AGENT_RUN_SECONDS.labels(kind).observe(time.monotonic() - started)
        for step in steps:
            AGENT_STEPS.labels(step["agent"], step["kind"]).inc()
        answer = None
        if not pending:
            last = result["messages"][-1]
            answer = (text_of(last) if isinstance(last, AIMessage) else "") or \
                "I could not find an answer to that. Try asking in other words."
        # Audit line: who, which model, which agents and tools. Questions and answers are not logged.
        log.info("run company=%s by=%s run=%s model=%s status=%s steps=%s seconds=%.1f", company, who, run_id,
                 models.used, status, "|".join(f"{s['agent']}:{s['kind']}" for s in steps) or "-",
                 time.monotonic() - started)
        return {"thread_id": run_id, "status": status, "answer": answer,
                "approval": {"id": pending[0].id, **pending[0].value} if pending else None,
                "steps": steps, "sources": toolbox.sources, "model": models.used}

    def run_workflow(company: str, key: str) -> dict:
        """One workflow run with the agents' read-only identity (nobody is signed in)."""
        workflow = WORKFLOWS[key]
        api = CoreApi(http, settings.core_api_url, settings.internal_token, company, agent=True)
        ai = api.get("/ai-settings")
        graph, models, toolbox = graph_for(api, ai, ai.get("company_name") or company, ["read-only agent"])
        run_id = store.new_run(company, AGENT_USER, workflow.name, kind="workflow", workflow=key)
        payload = {"messages": [HumanMessage(message_for(workflow))], "delegations": 0}
        try:
            return execute(graph, models, toolbox, run_id, payload, company, "workflow:" + key, kind="workflow")
        except HTTPException:
            store.set_status(run_id, "failed")
            raise

    def tick(now: datetime | None = None) -> list[str]:
        """Start every workflow that is due. Returns the ones started (used by tests)."""
        now = now or datetime.now(zone)
        started = []
        for row in store.enabled_workflows():
            if row["key"] in WORKFLOWS and is_due(row["run_at"], row["last_run_on"], now) \
                    and store.claim(row["company"], row["key"], now.date()):
                started.append(f"{row['company']}/{row['key']}")
                try:
                    run_workflow(row["company"], row["key"])
                except Exception as error:  # one failing workflow must not stop the others
                    log.warning("workflow %s/%s failed: %s", row["company"], row["key"], error)
        return started

    def scheduler(stop: threading.Event):
        while not stop.wait(settings.scheduler_seconds):
            try:
                tick()
            except Exception as error:
                log.warning("scheduler: %s", error)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        stop = threading.Event()
        if settings.scheduler_seconds > 0 and settings.internal_token:
            threading.Thread(target=scheduler, args=(stop,), daemon=True, name="workflows").start()
            log.info("workflow scheduler on (every %ss, time zone %s)", settings.scheduler_seconds, settings.timezone)
        yield
        stop.set()

    app = FastAPI(title="SupplySense agents", docs_url=None, redoc_url=None, lifespan=lifespan)
    instrument(app, "agents")
    app.state.tick = tick

    # Conversations ----------------------------------------------------------
    @app.get("/health")
    def health():
        return {"status": "ok", "service": "agents"}

    @app.get("/model-info")
    def model_info():
        """Which models are configured (for the platform admin's AI settings). Never returns a key, only whether one is set."""
        provider = settings.cloud_provider
        model = {"bedrock": settings.bedrock_model_id, "anthropic": settings.anthropic_model,
                 "openai": settings.openai_model}[provider]
        key_set = {"bedrock": bool(os.environ.get("AWS_ACCESS_KEY_ID") or os.environ.get("AWS_PROFILE")),
                   "anthropic": bool(settings.anthropic_api_key), "openai": bool(settings.openai_api_key)}[provider]
        return {"local": {"name": LOCAL_NAME, "model": settings.ollama_model},
                "cloud": {"provider": provider, "name": CLOUD_NAMES[provider], "model": model, "key_set": key_set}}

    @app.post("/runs")
    def start(data: RunIn, authorization: str | None = Header(default=None)):
        if data.agent is not None and data.agent not in SPECIALISTS:
            raise HTTPException(422, "Unknown agent")
        api, me, ai = person(data.company, authorization)
        user_id = me["user"]["id"]
        if data.thread_id:
            run = store.run(data.thread_id, data.company, user_id)
            if run is None or run["kind"] != "chat" or run["user_id"] != user_id:
                raise HTTPException(404, "Conversation not found")
            if run["status"] == "waiting":
                raise HTTPException(409, "Approve or reject the waiting action first")
            run_id = data.thread_id
        else:
            run_id = store.new_run(data.company, user_id, data.message)
        graph, models, toolbox = graph_for(api, ai, me["company"]["name"], me["company"]["roles"])
        payload = {"messages": [HumanMessage(data.message)], "delegations": 0, "direct": data.agent}
        return execute(graph, models, toolbox, run_id, payload, data.company, user_id)

    @app.post("/runs/{run_id}/resume")
    def resume(run_id: str, data: ResumeIn, authorization: str | None = Header(default=None)):
        api, me, ai = person(data.company, authorization)
        run = store.run(run_id, data.company, me["user"]["id"])
        if run is None:
            raise HTTPException(404, "Run not found")
        if run["status"] != "waiting":
            raise HTTPException(409, "Nothing is waiting for approval")
        # The approving person's token: the action runs with their roles and limits.
        graph, models, toolbox = graph_for(api, ai, me["company"]["name"], me["company"]["roles"])
        who = me["user"].get("name") or me["user"].get("username") or me["user"]["id"]
        decision = {"approved": data.approved, "by": who}
        return execute(graph, models, toolbox, run_id, Command(resume=decision), data.company, me["user"]["id"],
                       kind="resume")

    # Agent Studio -----------------------------------------------------------
    @app.get("/studio/runs")
    def list_runs(company: str = Query(max_length=100), status: str | None = Query(default=None, max_length=20),
                  authorization: str | None = Header(default=None)):
        _api, me, _ai = person(company, authorization)
        user_id = me["user"]["id"]
        return [{"id": r["id"], "kind": r["kind"], "workflow": r["workflow"], "title": r["title"],
                 "status": r["status"], "started_by": "you" if r["user_id"] == user_id else "workflow",
                 "created_at": r["created_at"], "updated_at": r["updated_at"]}
                for r in store.list_runs(company, user_id, status)]

    @app.get("/studio/runs/{run_id}")
    def get_run(run_id: str, company: str = Query(max_length=100), authorization: str | None = Header(default=None)):
        _api, me, _ai = person(company, authorization)
        run = store.run(run_id, company, me["user"]["id"])
        if run is None:
            raise HTTPException(404, "Run not found")
        state = reader.get_state({"configurable": {"thread_id": run_id}})
        conversation: list[dict] = []
        for message in state.values.get("messages", []):
            if isinstance(message, HumanMessage):
                conversation.append({"question": message.content, "answer": None})
            elif isinstance(message, AIMessage) and not message.tool_calls and conversation:
                conversation[-1]["answer"] = text_of(message)
        pending = list(getattr(state, "interrupts", ()) or ())
        return {"id": run["id"], "kind": run["kind"], "workflow": run["workflow"], "title": run["title"],
                "status": run["status"], "created_at": run["created_at"], "updated_at": run["updated_at"],
                "conversation": conversation, "steps": state.values.get("steps", []),
                "approval": {"id": pending[0].id, **pending[0].value} if pending and run["status"] == "waiting"
                else None}

    @app.get("/studio/workflows")
    def list_workflows(company: str = Query(max_length=100), authorization: str | None = Header(default=None)):
        _api, me, _ai = person(company, authorization)
        saved, last = store.workflow_settings(company), store.last_runs(company)
        can_change = bool(MANAGE_ROLES.intersection(me["company"]["roles"]))
        return {"timezone": settings.timezone, "scheduler": bool(settings.internal_token), "workflows": [{
            "key": w.key, "name": w.name, "agent": w.agent, "description": w.description,
            "enabled": saved.get(w.key, {}).get("enabled", False),
            "run_at": saved.get(w.key, {}).get("run_at", w.default_time),
            "last_run": {k: last[w.key][k] for k in ("id", "status", "created_at")} if w.key in last else None,
            "can_change": can_change} for w in WORKFLOWS.values()]}

    def manager(company: str, authorization: str | None, key: str):
        _api, me, _ai = person(company, authorization)
        if key not in WORKFLOWS:
            raise HTTPException(404, "Workflow not found")
        if not MANAGE_ROLES.intersection(me["company"]["roles"]):
            raise HTTPException(403, "Only owners and admins manage workflows")
        return me

    @app.put("/studio/workflows/{key}")
    def save_workflow(key: str, data: WorkflowIn, company: str = Query(max_length=100),
                      authorization: str | None = Header(default=None)):
        me = manager(company, authorization, key)
        if not valid_time(data.run_at):
            raise HTTPException(422, "Time must be HH:MM")
        store.save_workflow(company, key, data.enabled, data.run_at, me["user"]["id"])
        return list_workflows(company, authorization)

    # Document agent ---------------------------------------------------------
    def cloud_document_reader():
        """(name, read(data, media_type)) for the configured cloud provider, or None (OpenAI: text path)."""
        if document_reader is not None:
            return (CLOUD_NAMES[settings.cloud_provider], document_reader)
        if settings.cloud_provider == "bedrock":
            client = bedrock_client(settings.bedrock_region)
            return ("Amazon Bedrock", lambda data, kind: read_with_bedrock(client, settings.bedrock_model_id, data, kind))
        if settings.cloud_provider == "anthropic" and settings.anthropic_api_key:
            return ("Anthropic", lambda data, kind: read_with_anthropic(http, settings.anthropic_api_key,
                                                                        settings.anthropic_model, data, kind))
        return None

    @app.post("/documents/read")
    def read_document(data: DocumentIn, authorization: str | None = Header(default=None)):
        api, me, ai = person(data.company, authorization)
        if not {"ap", "owner", "admin"}.intersection(me["company"]["roles"]):
            raise HTTPException(403, "Only AP, owners and admins enter supplier invoices")
        try:
            content = base64.b64decode(data.data_base64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, "The file could not be decoded")
        started = time.monotonic()
        try:
            cloud_reader = cloud_document_reader() if ai["use_cloud"] else None
            result = read_invoice(content, data.content_type, ai["use_cloud"], cloud_reader, models_for(ai), api)
        except DocumentError as error:
            raise HTTPException(422, str(error))
        except ModelUnavailable as error:
            log.warning("document reading failed company=%s: %s", data.company, error)
            raise HTTPException(503, "The AI model is not available right now (is Ollama running?)")
        DOCUMENTS.labels(result["model"], "yes" if result["purchase_order_id"] else "no").inc()
        log.info("document company=%s by=%s model=%s lines=%d matched=%s seconds=%.1f", data.company,
                 me["user"]["id"], result["model"], len(result["read"]["lines"]), bool(result["purchase_order_id"]),
                 time.monotonic() - started)
        return result

    # Document inbox ----------------------------------------------------------
    def inbox_person(company: str, authorization: str | None):
        api, me, ai = person(company, authorization)
        roles = set(me["company"]["roles"])
        kinds = {k for k, info in inbox.KINDS.items() if roles & info["roles"]}
        if not kinds:
            raise HTTPException(403, "Your role does not handle incoming orders or bills")
        return api, me, ai, kinds

    def order_reader(ai: dict):
        if ai["use_cloud"] and settings.cloud_provider == "anthropic" and settings.anthropic_api_key:
            return ("Anthropic", lambda data, kind: inbox.read_order_with_anthropic(
                http, settings.anthropic_api_key, settings.anthropic_model, data, kind))
        return None

    def read_into_inbox(api: CoreApi, ai: dict, company: str, user: str, kind: str, content: bytes, content_type: str,
                        source: str, **where) -> list[str]:
        """Read one file into one or more pending drafts (an Excel list can hold several orders)."""
        try:
            if kind == "supplier_invoice":
                cloud_reader = cloud_document_reader() if ai["use_cloud"] else None
                draft = read_invoice(content, content_type, ai["use_cloud"], cloud_reader, models_for(ai), api)
                DOCUMENTS.labels(draft["model"], "yes" if draft["purchase_order_id"] else "no").inc()
                return [store.add_intake(company, kind, source, draft, user, model=draft["model"], **where)]
            if content_type in inbox.EXCEL:
                raws, model = inbox.read_excel(content), "Excel"
            else:
                raw, model = inbox.read_order(content, content_type, order_reader(ai), models_for(ai))
                raws = [raw]
            return [store.add_intake(company, kind, source, inbox.order_draft(api, raw, kind), user, model=model,
                                     **where) for raw in raws]
        except (DocumentError, ModelUnavailable, CoreApiError) as error:
            detail = getattr(error, "detail", None) or str(error)
            store.add_intake(company, kind, source, None, user, status="failed", error=detail, **where)
            raise DocumentError(detail)

    @app.get("/intake")
    def list_intake(company: str = Query(max_length=100), authorization: str | None = Header(default=None)):
        _api, _me, _ai, kinds = inbox_person(company, authorization)
        mailboxes = {k: f"{info['mailbox']}@{company}.{settings.mail_domain}"
                     for k, info in inbox.KINDS.items() if info["mailbox"] and k in kinds}
        return {"items": store.list_intake(company, kinds), "kinds": sorted(kinds), "mailboxes": mailboxes,
                "email_on": bool(settings.mailpit_url)}

    @app.post("/intake/upload")
    def upload_intake(data: IntakeUploadIn, authorization: str | None = Header(default=None)):
        api, me, ai, kinds = inbox_person(data.company, authorization)
        if data.kind not in kinds:
            raise HTTPException(403, "Your role cannot create this kind of document")
        try:
            content = base64.b64decode(data.data_base64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, "The file could not be decoded")
        if data.content_type in inbox.EXCEL and data.kind == "supplier_invoice":
            raise HTTPException(422, "Supplier invoices are read from PDFs; Excel lists are for orders")
        try:
            ids = read_into_inbox(api, ai, data.company, me["user"]["id"], data.kind, content, data.content_type,
                                  source="upload", filename=data.filename)
        except DocumentError as error:
            raise HTTPException(422, str(error))
        log.info("intake upload company=%s by=%s kind=%s drafts=%d", data.company, me["user"]["id"], data.kind, len(ids))
        return {"added": len(ids)}

    @app.post("/intake/check-mail")
    def check_mail(company: str = Query(max_length=100), authorization: str | None = Header(default=None)):
        api, me, ai, kinds = inbox_person(company, authorization)
        if not settings.mailpit_url:
            raise HTTPException(409, "Email intake is not set up (AGENTS_MAILPIT_URL is empty)")
        try:
            mails = inbox.new_mail(http, settings.mailpit_url, company, settings.mail_domain,
                                   lambda mail_id: store.mail_seen(company, mail_id))
        except DocumentError as error:
            raise HTTPException(502, str(error))
        added, failed = 0, 0
        for mail in mails:
            if mail["kind"] not in kinds:
                continue  # someone with that role reads it
            try:
                added += len(read_into_inbox(api, ai, company, me["user"]["id"], mail["kind"], mail["data"],
                                             mail["content_type"], source="email", mail_id=mail["mail_id"],
                                             filename=mail["filename"], sender=mail["sender"], subject=mail["subject"]))
            except DocumentError:
                failed += 1
        log.info("intake mail company=%s by=%s added=%d failed=%d", company, me["user"]["id"], added, failed)
        return {"added": added, "failed": failed}

    @app.post("/intake/{item_id}/approve")
    def approve_intake(item_id: str, company: str = Query(max_length=100),
                       authorization: str | None = Header(default=None)):
        api, me, _ai, kinds = inbox_person(company, authorization)
        item = store.intake_item(company, item_id)
        if item is None or item["kind"] not in kinds:
            raise HTTPException(404, "Not found")
        if not store.claim_intake(item_id):
            raise HTTPException(409, "This draft was already decided")
        note = f"From the Document inbox: {item['filename'] or 'file'}" + (f" (email from {item['sender']})" if item["sender"] else "")
        try:
            made = inbox.create(api, item["kind"], item["draft"] or {}, note[:1000])
        except CoreApiError as error:
            store.claim_intake(item_id, back=True, error=error.detail)
            raise HTTPException(error.status if error.status < 500 else 502, error.detail)
        store.decide_intake(item_id, "approved", me["user"]["id"], result=made)
        log.info("intake approved company=%s by=%s kind=%s created=%s", company, me["user"]["id"], item["kind"],
                 made.get("number"))
        return store.intake_item(company, item_id)

    @app.post("/intake/{item_id}/reject")
    def reject_intake(item_id: str, company: str = Query(max_length=100),
                      authorization: str | None = Header(default=None)):
        _api, me, _ai, kinds = inbox_person(company, authorization)
        item = store.intake_item(company, item_id)
        if item is None or item["kind"] not in kinds:
            raise HTTPException(404, "Not found")
        store.decide_intake(item_id, "rejected", me["user"]["id"])
        return store.intake_item(company, item_id)

    @app.post("/studio/workflows/{key}/run")
    def run_now(key: str, company: str = Query(max_length=100), authorization: str | None = Header(default=None)):
        manager(company, authorization, key)
        if not settings.internal_token:
            raise HTTPException(409, "Workflows are not set up (AGENTS_INTERNAL_TOKEN is empty)")
        try:
            return run_workflow(company, key)
        except CoreApiError as error:
            raise HTTPException(error.status, error.detail)

    return app


app = create_app(default_settings, httpx2.Client())
