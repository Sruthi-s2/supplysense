"""A fake core API (one company's data and permissions) and scripted chat models, so no LLM is needed in tests."""

from __future__ import annotations

import json

import httpx2
import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver

from app.config import Settings
from app.main import create_app
from app.store import Store

SETTINGS = Settings(core_api_url="http://core-api:8000", ollama_url="http://ollama:11434",
                    internal_token="agents-secret", scheduler_seconds=0)
AGENT_SECRET = "agents-secret"
TOKEN, OTHER_TOKEN = "person-token", "colleague-token"

SUPPLIER_INVOICES = [
    {"id": "si-1", "number": "SI-00001", "supplier_invoice_number": "BB-77", "supplier_name": "Bean Brothers",
     "status": "exception", "currency": "EUR", "invoice_total": "500.00", "payable_total": "400.00",
     "amount_to_pay": "400.00", "connected": True, "dispute": None},
    {"id": "si-2", "number": "SI-00002", "supplier_invoice_number": "X-1", "supplier_name": "Offline Co",
     "status": "paid", "currency": "EUR", "invoice_total": "90.00", "amount_to_pay": "90.00", "connected": False,
     "dispute": None},
]
SALES_ORDERS = [{"id": "so-1", "number": "SO-00005", "customer_name": "Hotel Nord", "status": "new",
                 "currency": "EUR", "total": "250.00", "connected": True}]
PRODUCTS = [{"id": "p-1", "sku": "ESP-1", "name": "Espresso beans 1kg", "unit": "kg", "unit_price": "18.00",
             "stock_on_hand": "2", "reorder_level": "10", "low_stock": True},
            {"id": "p-2", "sku": "MUG-1", "name": "Mug", "unit": "each", "unit_price": "4.00",
             "stock_on_hand": "50", "reorder_level": "5", "low_stock": False}]
PARTNERS = [{"id": "s-1", "name": "Bean Brothers", "connection_status": "connected", "currency": "EUR"},
            {"id": "s-2", "name": "Bean Barn", "connection_status": "offline", "currency": "EUR"}]
PURCHASE_ORDERS = [{"id": "po-7", "number": "PO-00007", "partner_id": "s-2", "supplier_name": "Bean Barn",
                    "status": "partially_received", "currency": "EUR", "total": "300.00",
                    "lines": [{"id": "pl-1", "description": "Espresso beans 1kg", "quantity": "10", "unit_price": "18"},
                              {"id": "pl-2", "description": "Paper cups 12oz (box of 50)", "quantity": "4",
                               "unit_price": "30"}]}]
RECEIVABLES = {
    "as_of": "2026-12-01", "total_outstanding": "300.00", "overdue_outstanding": "200.00",
    "buckets": {"not_due": "100.00", "1_7": "0", "8_14": "200.00", "15_30": "0", "over_30": "0"},
    "invoices": [
        {"invoice_id": "ci-1", "number": "INV-00010", "customer_name": "Corner Cafe", "connected": False,
         "currency": "EUR", "outstanding": "200.00", "days_overdue": 9, "next_reminder_on": "2026-11-30",
         "late_risk": 0.8, "late_risk_reason": "usually pays 12 days late"},
        {"invoice_id": "ci-2", "number": "INV-00011", "customer_name": "Hotel Nord", "connected": True,
         "currency": "EUR", "outstanding": "100.00", "days_overdue": -5, "next_reminder_on": "2026-12-03"},
    ],
}


class FakeCoreApi:
    def __init__(self):
        self.requests: list[httpx2.Request] = []
        self.other_roles = ["ap", "ar"]
        self.ai = {"platform_cloud_enabled": False, "cloud_opt_in": False, "use_cloud": False,
                   "provider": "Local model (Qwen)", "can_change": False}

    def posts(self) -> list[tuple[str, dict | None, str]]:
        return [(r.url.path.removeprefix("/companies/ember"), json.loads(r.content) if r.content else None,
                 r.headers.get("authorization")) for r in self.requests if r.method == "POST"]

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        agent = request.headers.get("x-agent-token")
        if agent is not None:  # the agents' read-only identity (scheduled workflows)
            if agent != AGENT_SECRET:
                return httpx2.Response(401, json={"detail": "Invalid agent token"})
            if request.method != "GET":
                return httpx2.Response(403, json={"detail": "Read only"})
            token = "agent"
        elif token not in (TOKEN, OTHER_TOKEN):
            return httpx2.Response(401, json={"detail": "Not signed in"})
        if not request.url.path.startswith("/companies/ember/"):
            return httpx2.Response(404, json={"detail": "Company not found"})
        path = request.url.path.removeprefix("/companies/ember")
        q = request.url.params.get("q", "").upper()
        status = request.url.params.get("status")
        ok = lambda data, code=200: httpx2.Response(code, json=data)  # noqa: E731
        if request.method == "POST":
            if path == "/collections/reminders/run":
                return ok({"as_of": "2026-12-01", "sent": [{"number": "INV-00010"}]})
            if path.endswith("/approve"):
                return ok({"number": "SI-00001", "status": "approved", "amount_to_pay": "400.00"})
            return ok({"number": "NEW-1", "status": "created"}, 201)
        if path == "/me":
            user = "u-1" if token == TOKEN else "u-2"
            roles = ["owner"] if token == TOKEN else self.other_roles
            return ok({"company": {"alias": "ember", "name": "Ember Roasters", "roles": roles},
                       "user": {"id": user, "username": user}})
        if path == "/ai-settings":
            return ok({**self.ai, "company_name": "Ember Roasters"})
        if path == "/supplier-invoices":
            return ok([r for r in SUPPLIER_INVOICES if (not q or q in r["number"] or q in r["supplier_invoice_number"]
                                                        or q in r["supplier_name"].upper())
                       and (not status or r["status"] == status)])
        if path.startswith("/supplier-invoices/"):
            return ok(next(r for r in SUPPLIER_INVOICES if r["id"] == path.rsplit("/", 1)[1]))
        if path == "/sales-orders":
            return ok([r for r in SALES_ORDERS if not q or q in r["number"]])
        if path.startswith("/sales-orders/"):
            return ok(SALES_ORDERS[0])
        if path == "/collections":
            return ok(RECEIVABLES)
        if path == "/products":
            return ok([p for p in PRODUCTS if not q or q in p["sku"] or q in p["name"].upper()])
        if path == "/purchase-orders":
            return ok([{k: v for k, v in p.items() if k != "lines"} for p in PURCHASE_ORDERS
                       if not q or q in p["number"] or q in p["supplier_name"].upper()])
        if path.startswith("/purchase-orders/"):
            return ok(PURCHASE_ORDERS[0])
        if path.startswith("/partners/"):
            return ok(next(p for p in PARTNERS if p["id"] == path.rsplit("/", 1)[1]))
        if path == "/partners":
            return ok([p for p in PARTNERS if not q or q in p["name"].upper()])
        return ok([])


class ScriptedChat(BaseChatModel):
    """Plays the language model: returns the given replies in order and records every call."""

    replies: list = []
    calls: list = []
    fail: bool = False

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        self.calls.append({"tools": [t["function"]["name"] for t in tools]})
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if self.fail:
            raise ConnectionError("model down")
        if not self.calls or "messages" in self.calls[-1]:
            self.calls.append({"tools": []})
        self.calls[-1]["messages"] = list(messages)
        return ChatResult(generations=[ChatGeneration(message=self.replies.pop(0))])

    # Helpers to write scripts -------------------------------------------------
    def say(self, text: str):
        self.replies.append(AIMessage(content=text))

    def use(self, name: str, **args):
        self.replies.append(AIMessage(content="", tool_calls=[
            {"name": name, "args": args, "id": f"call-{len(self.replies)}", "type": "tool_call"}]))

    def delegate(self, agent: str, task: str):
        self.use("delegate", agent=agent, task=task)


@pytest.fixture
def core():
    return FakeCoreApi()


@pytest.fixture
def model():
    return ScriptedChat(replies=[], calls=[])


@pytest.fixture
def cloud():
    return ScriptedChat(replies=[], calls=[])


@pytest.fixture
def client(core, model, cloud):
    http = httpx2.Client(transport=httpx2.MockTransport(core.handle))
    app = create_app(SETTINGS, http, store=Store("sqlite://"), checkpointer=InMemorySaver(),
                     local=lambda: model, cloud=lambda: cloud)
    return TestClient(app)


def ask(client, message: str, thread_id: str | None = None, token: str = TOKEN, company: str = "ember"):
    return client.post("/runs", json={"company": company, "message": message, "thread_id": thread_id},
                       headers={"Authorization": f"Bearer {token}"})


def decide(client, thread_id: str, approved: bool, token: str = TOKEN):
    return client.post(f"/runs/{thread_id}/resume", json={"company": "ember", "approved": approved},
                       headers={"Authorization": f"Bearer {token}"})
