"""What the agents can do. Every call goes to the core API with the person's own token (see core_api.py).

Read tools answer questions. Action tools work in two steps:
    prepare  checks the request against live data and describes it (a Proposal); nothing changes yet
    execute  runs it, only after a person approved it (the graph pauses in between; see graph.py)
The HTTP call an action makes is fixed here in code, never taken from the model.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from app.core_api import CoreApi, CoreApiError
from app.rag import HelpIndex

# Document kinds and where they live in the core API.
KINDS = {
    "purchase_order": "/purchase-orders",
    "sales_order": "/sales-orders",
    "supplier_invoice": "/supplier-invoices",
    "customer_invoice": "/customer-invoices",
    "dispute": "/disputes",
}
DISPUTE_REASONS = ["short_delivery", "price", "quality", "wrong_item", "other"]
DISPUTE_IN_PROGRESS = {"open", "proposed"}
LIST_LIMIT = 10
TEXT_LIMIT = 6000  # characters of one tool result sent back to the model


class ToolFailed(Exception):
    pass


@dataclass
class Proposal:
    kind: str     # e.g. "approve_supplier_invoice"
    title: str    # e.g. "Approve for payment"
    summary: str  # one sentence the person reads before approving
    method: str = "POST"
    path: str = ""
    body: dict | None = None
    extra: dict = field(default_factory=dict)

    def card(self) -> dict:
        return {"kind": self.kind, "title": self.title, "summary": self.summary}


def _schema(properties: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": properties, "required": required or []}


def _tool(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    """A tool description in the common function format that every LangChain chat model accepts."""
    return {"type": "function", "function": {"name": name, "description": description,
                                             "parameters": _schema(properties, required)}}


def find_documents_tool(kinds: list[str]) -> dict:
    return _tool("find_documents", "List this company's documents of one kind, newest first, optionally filtered.", {
        "kind": {"type": "string", "enum": kinds},
        "status": {"type": "string", "description": "Optional status, e.g. exception, issued, sent, new, open"},
        "query": {"type": "string", "description": "Optional search text: a number, a company name or a reference"},
    }, ["kind"])


def get_document_tool(kinds: list[str]) -> dict:
    return _tool("get_document", "Full details of one document by its number (e.g. PO-00012, SI-00004, INV-00031).",
                 {"kind": {"type": "string", "enum": kinds}, "number": {"type": "string"}}, ["kind", "number"])


SEARCH_HELP = _tool("search_help", "Search the SupplySense help pages: how things work, rules, statuses, roles, limits.",
                    {"query": {"type": "string"}}, ["query"])
GET_RECEIVABLES = _tool("get_receivables", "Money customers owe this company: totals, aging, overdue invoices with "
                        "late-payment risk.", {"only_overdue": {"type": "boolean"}})
SEARCH_PRODUCTS = _tool("search_products", "Search this company's catalogue: SKU, name, price, stock, low stock.", {
    "query": {"type": "string", "description": "Search text; leave empty to list products"},
    "only_low_stock": {"type": "boolean"}})
FIND_SUPPLIERS = _tool("find_suppliers", "List this company's suppliers, optionally by name.",
                       {"query": {"type": "string"}})

# Actions: each needs a person's approval before it runs.
SEND_REMINDERS = _tool("send_reminders", "Send all payment reminders that are due today (asks a person first).", {})
RECORD_PAYMENT = _tool("record_customer_payment", "Record money received from an offline customer on an invoice "
                       "(asks a person first).", {"invoice_number": {"type": "string"}, "amount": {"type": "number"}},
                       ["invoice_number", "amount"])
APPROVE_INVOICE = _tool("approve_supplier_invoice", "Approve a supplier invoice for payment (asks a person first).",
                        {"invoice_number": {"type": "string"}}, ["invoice_number"])
RAISE_DISPUTE = _tool("raise_dispute", "Raise a dispute about a supplier invoice (asks a person first).", {
    "invoice_number": {"type": "string", "description": "Our number (SI-...) or the supplier's invoice number"},
    "reason": {"type": "string", "enum": DISPUTE_REASONS},
    "claimed_amount": {"type": "number"},
    "description": {"type": "string", "description": "What happened, in a few sentences"},
}, ["invoice_number", "reason", "claimed_amount", "description"])
ACCEPT_ORDER = _tool("accept_sales_order", "Accept a new sales order from a customer (asks a person first).",
                     {"order_number": {"type": "string"}}, ["order_number"])
DRAFT_PO = _tool("draft_purchase_order", "Create a draft purchase order to a supplier from catalogue products "
                 "(asks a person first; it stays a draft until someone submits it).", {
                     "supplier_name": {"type": "string"},
                     "lines": {"type": "array", "items": {"type": "object", "properties": {
                         "sku": {"type": "string"}, "quantity": {"type": "number"}}, "required": ["sku", "quantity"]}},
                     "notes": {"type": "string"},
                 }, ["supplier_name", "lines"])

ACTIONS = {"send_reminders", "record_customer_payment", "approve_supplier_invoice", "raise_dispute",
           "accept_sales_order", "draft_purchase_order"}


def compact(value):
    """Leave out internal ids, people ids and empty values: shorter for the model, nothing it needs is lost."""
    if isinstance(value, dict):
        return {k: compact(v) for k, v in value.items()
                if v not in (None, [], "") and k != "id" and not k.endswith(("_id", "_by"))}
    if isinstance(value, list):
        return [compact(v) for v in value]
    return value


def _money(value, places: str = "0.01") -> Decimal:
    try:
        amount = Decimal(str(value)).quantize(Decimal(places))
    except (InvalidOperation, ValueError):
        raise ToolFailed(f"Not a number: {value}")
    if amount <= 0:
        raise ToolFailed("The amount must be more than zero")
    return amount


def _dec(value) -> Decimal:
    return Decimal(str(value))


class Toolbox:
    def __init__(self, api: CoreApi, help_index: HelpIndex):
        self.api = api
        self.help = help_index
        self.sources: list[dict] = []

    # Reads ---------------------------------------------------------------------
    def read(self, name: str, arguments: dict) -> str:
        """Run a read tool. Errors are returned as text, so the agent can explain them."""
        handler = getattr(self, f"read_{name}", None)
        try:
            if handler is None:
                raise ToolFailed(f"Unknown tool {name}")
            result = handler(**(arguments or {}))
        except TypeError as error:
            result = {"error": f"Wrong arguments: {error}"}
        except (ToolFailed, CoreApiError) as error:
            result = {"error": str(error)}
        return _text(result)

    def read_search_help(self, query: str):
        passages = self.help.search(query)
        for p in passages:
            if all(s["source"] != p.source for s in self.sources):
                self.sources.append({"title": p.title, "source": p.source})
        return {"passages": [{"page": p.title, "text": p.text} for p in passages]} or {"passages": []}

    def read_find_documents(self, kind: str, status: str | None = None, query: str | None = None):
        rows = self.api.get(self._path(kind), {"status": status, "q": query})
        return {"kind": kind, "count": len(rows), "showing": min(len(rows), LIST_LIMIT),
                "documents": compact(rows[:LIST_LIMIT])}

    def read_get_document(self, kind: str, number: str):
        return compact(self.find(kind, number))

    def read_get_receivables(self, only_overdue: bool = False):
        data = self.api.get("/collections")
        rows = [r for r in data["invoices"] if r["days_overdue"] > 0] if only_overdue else data["invoices"]
        rows = sorted(rows, key=lambda r: r["days_overdue"], reverse=True)
        return compact({"as_of": data["as_of"], "total_outstanding": data["total_outstanding"],
                        "overdue_outstanding": data["overdue_outstanding"], "aging_buckets": data["buckets"],
                        "invoice_count": len(rows), "invoices_most_overdue_first": rows[:LIST_LIMIT]})

    def read_search_products(self, query: str = "", only_low_stock: bool = False):
        rows = self.api.get("/products", {"q": query})
        if only_low_stock:
            rows = [r for r in rows if r.get("low_stock")]
        return {"count": len(rows), "products": compact(rows[:LIST_LIMIT * 2])}

    def read_find_suppliers(self, query: str = ""):
        rows = self.api.get("/partners", {"kind": "supplier", "q": query})
        return {"count": len(rows), "suppliers": [
            {"name": r["name"], "connected": r["connection_status"] == "connected", "currency": r["currency"]}
            for r in rows[:LIST_LIMIT * 2]]}

    # Actions: prepare ----------------------------------------------------------
    def prepare(self, name: str, arguments: dict) -> Proposal:
        handler = getattr(self, f"prepare_{name}", None)
        if handler is None:
            raise ToolFailed(f"Unknown action {name}")
        try:
            return handler(**(arguments or {}))
        except TypeError as error:
            raise ToolFailed(f"Wrong arguments: {error}")

    def prepare_send_reminders(self):
        data = self.api.get("/collections")
        due = [r for r in data["invoices"] if r.get("next_reminder_on") and r["next_reminder_on"] <= data["as_of"]]
        if not due:
            raise ToolFailed("No payment reminders are due today")
        names = sorted({r["customer_name"] for r in due})
        return Proposal("send_reminders", "Send payment reminders",
                        f"Email {len(due)} due reminder(s) to {', '.join(names[:5])}"
                        f"{' and others' if len(names) > 5 else ''}.",
                        path="/collections/reminders/run")

    def prepare_record_customer_payment(self, invoice_number: str, amount):
        data = self.api.get("/collections")
        row = next((r for r in data["invoices"] if r["number"].upper() == str(invoice_number).strip().upper()), None)
        if row is None:
            raise ToolFailed(f"{invoice_number} is not an open customer invoice")
        if row["connected"]:
            raise ToolFailed("This customer is connected: their payment arrives through SupplySense by itself")
        paid = _money(amount)
        if paid > _dec(row["outstanding"]):
            raise ToolFailed(f"Only {row['currency']} {_dec(row['outstanding']):,.2f} is still owed")
        return Proposal("record_customer_payment", "Record a payment",
                        f"Record {row['currency']} {paid:,.2f} received from {row['customer_name']} on {row['number']}.",
                        path=f"/collections/invoices/{row['invoice_id']}/payments", body={"amount": str(paid)})

    def prepare_approve_supplier_invoice(self, invoice_number: str):
        invoice = self.find("supplier_invoice", invoice_number)
        if invoice["status"] not in ("matched", "exception"):
            raise ToolFailed(f"Invoice {invoice['number']} is {invoice['status']}; only matched or exception "
                             "invoices can be approved")
        if (invoice.get("dispute") or {}).get("status") in DISPUTE_IN_PROGRESS:
            raise ToolFailed("A dispute about this invoice is in progress; it cannot be approved yet")
        to_pay = _dec(invoice["amount_to_pay"])
        if to_pay <= 0:
            raise ToolFailed("Nothing is payable yet: no billed goods have been received")
        note = ""
        if to_pay < _dec(invoice["invoice_total"]):
            note = f" (billed {invoice['currency']} {_dec(invoice['invoice_total']):,.2f}; only received goods at " \
                   "the agreed price are paid)"
        return Proposal("approve_supplier_invoice", "Approve for payment",
                        f"Approve {invoice['number']} from {invoice['supplier_name']}: pay {invoice['currency']} "
                        f"{to_pay:,.2f}{note}.", path=f"/supplier-invoices/{invoice['id']}/approve")

    def prepare_raise_dispute(self, invoice_number: str, reason: str, claimed_amount, description: str):
        if reason not in DISPUTE_REASONS:
            raise ToolFailed(f"Reason must be one of {', '.join(DISPUTE_REASONS)}")
        invoice = self.find("supplier_invoice", invoice_number)
        if not invoice["connected"]:
            raise ToolFailed("Disputes are only for invoices from connected suppliers; contact this supplier directly")
        if invoice["status"] not in ("matched", "exception"):
            raise ToolFailed(f"Invoice {invoice['number']} is {invoice['status']}; only matched or exception "
                             "invoices can be disputed")
        if (invoice.get("dispute") or {}).get("status") in DISPUTE_IN_PROGRESS:
            raise ToolFailed(f"Dispute {invoice['dispute']['number']} about this invoice is already in progress")
        amount = _money(claimed_amount)
        if amount > _dec(invoice["invoice_total"]):
            raise ToolFailed("The claim cannot be more than the invoice total")
        description = str(description).strip()[:2000] or "See the invoice."
        return Proposal("raise_dispute", "Raise a dispute",
                        f"Dispute {invoice['number']} from {invoice['supplier_name']} ({reason.replace('_', ' ')}), "
                        f"claiming {invoice['currency']} {amount:,.2f}: {description}",
                        path="/disputes", body={"supplier_invoice_id": invoice["id"], "reason": reason,
                                                "description": description, "claimed_amount": str(amount)})

    def prepare_accept_sales_order(self, order_number: str):
        order = self.find("sales_order", order_number)
        if order["status"] != "new":
            raise ToolFailed(f"Order {order['number']} is {order['status']}; only new orders can be accepted")
        return Proposal("accept_sales_order", "Accept the order",
                        f"Accept {order['number']} from {order['customer_name']}: {order['currency']} "
                        f"{_dec(order['total']):,.2f}.", path=f"/sales-orders/{order['id']}/accept")

    def prepare_draft_purchase_order(self, supplier_name: str, lines: list, notes: str | None = None):
        suppliers = self.api.get("/partners", {"kind": "supplier", "q": supplier_name})
        exact = [s for s in suppliers if s["name"].lower() == str(supplier_name).strip().lower()]
        matches = exact or suppliers
        if len(matches) != 1:
            names = ", ".join(s["name"] for s in suppliers[:5]) or "none"
            raise ToolFailed(f"Say exactly which supplier: '{supplier_name}' matches {names}")
        supplier = matches[0]
        if not lines:
            raise ToolFailed("A purchase order needs at least one line")
        body_lines, described, total = [], [], Decimal(0)
        for line in lines:
            sku = str(line.get("sku", "")).strip()
            product = next((p for p in self.api.get("/products", {"q": sku}) if p["sku"].upper() == sku.upper()), None)
            if product is None:
                raise ToolFailed(f"No product with SKU {sku}")
            quantity = _money(line.get("quantity"), "0.001")
            price = _dec(product["unit_price"])
            body_lines.append({"product_id": product["id"], "description": product["name"], "quantity": str(quantity),
                               "unit": product["unit"], "unit_price": str(price)})
            described.append(f"{quantity.normalize():f} {product['unit']} {product['name']}")
            total += quantity * price
        return Proposal("draft_purchase_order", "Create a draft purchase order",
                        f"Draft a purchase order to {supplier['name']}: {'; '.join(described)} "
                        f"(about {supplier['currency']} {total:,.2f} at catalogue prices). It stays a draft.",
                        path="/purchase-orders",
                        body={"partner_id": supplier["id"], "notes": (notes or "Drafted by the Procurement agent")[:1000],
                              "lines": body_lines})

    # Actions: execute (after approval) -----------------------------------------
    def execute(self, proposal: Proposal) -> str:
        try:
            result = self.api.post(proposal.path, proposal.body)
        except CoreApiError as error:
            return _text({"done": False, "error": error.detail})
        if proposal.kind == "send_reminders":
            return _text({"done": True, "reminders_sent": len(result.get("sent", []))})
        return _text({"done": True, "result": compact({k: result.get(k) for k in ("number", "status", "outstanding",
                                                                                  "amount_to_pay", "total")})
                      if isinstance(result, dict) else "ok"})

    # Helpers -------------------------------------------------------------------
    @staticmethod
    def _path(kind: str) -> str:
        if kind not in KINDS:
            raise ToolFailed(f"Kind must be one of {', '.join(KINDS)}")
        return KINDS[kind]

    def find(self, kind: str, number: str) -> dict:
        """Look a document up by its number (or the supplier's own invoice number), then fetch it in full."""
        path = self._path(kind)
        wanted = str(number).strip().upper()
        rows = self.api.get(path, {"q": number})
        match = next((r for r in rows if wanted in (str(r.get("number", "")).upper(),
                                                     str(r.get("supplier_invoice_number", "")).upper())), None)
        if match is None:
            raise ToolFailed(f"No {kind.replace('_', ' ')} numbered {number}")
        return self.api.get(f"{path}/{match['id']}")


def _text(result) -> str:
    text = json.dumps(result, default=str)
    return text if len(text) <= TEXT_LIMIT else text[:TEXT_LIMIT] + " …(cut)"
