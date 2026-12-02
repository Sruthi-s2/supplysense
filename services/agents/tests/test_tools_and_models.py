"""Tool checks before an action is proposed, help search, and repairs of small-model slips."""

import json

import httpx2
import pytest
from langchain_core.messages import AIMessage

from app.core_api import CoreApi
from app.models import repair_tool_calls
from app.rag import HelpIndex
from app.tools import Toolbox, ToolFailed
from tests.conftest import TOKEN, FakeCoreApi


@pytest.fixture
def toolbox():
    core = FakeCoreApi()
    api = CoreApi(httpx2.Client(transport=httpx2.MockTransport(core.handle)), "http://core-api:8000", TOKEN, "ember")
    return Toolbox(api, HelpIndex())


def test_draft_purchase_order_uses_catalogue_prices(toolbox):
    proposal = toolbox.prepare("draft_purchase_order", {"supplier_name": "bean brothers",
                                                        "lines": [{"sku": "esp-1", "quantity": 20}]})
    assert proposal.path == "/purchase-orders"
    assert proposal.body["partner_id"] == "s-1"
    assert proposal.body["lines"] == [{"product_id": "p-1", "description": "Espresso beans 1kg", "quantity": "20.000",
                                       "unit": "kg", "unit_price": "18.00"}]
    assert "about EUR 360.00" in proposal.summary


def test_draft_purchase_order_needs_a_clear_supplier_and_known_products(toolbox):
    with pytest.raises(ToolFailed, match="Bean Brothers, Bean Barn"):
        toolbox.prepare("draft_purchase_order", {"supplier_name": "bean", "lines": [{"sku": "ESP-1", "quantity": 1}]})
    with pytest.raises(ToolFailed, match="No product with SKU NOPE"):
        toolbox.prepare("draft_purchase_order", {"supplier_name": "Bean Barn", "lines": [{"sku": "NOPE", "quantity": 1}]})


def test_payment_and_dispute_checks(toolbox):
    with pytest.raises(ToolFailed, match="connected"):
        toolbox.prepare("record_customer_payment", {"invoice_number": "INV-00011", "amount": 50})
    with pytest.raises(ToolFailed, match="Only EUR 200.00"):
        toolbox.prepare("record_customer_payment", {"invoice_number": "INV-00010", "amount": 500})
    ok = toolbox.prepare("record_customer_payment", {"invoice_number": "inv-00010", "amount": "150"})
    assert ok.path == "/collections/invoices/ci-1/payments" and ok.body == {"amount": "150.00"}
    dispute = toolbox.prepare("raise_dispute", {"invoice_number": "BB-77", "reason": "short_delivery",
                                                "claimed_amount": 100, "description": "2 bags missing"})
    assert dispute.body == {"supplier_invoice_id": "si-1", "reason": "short_delivery",
                            "description": "2 bags missing", "claimed_amount": "100.00"}


def test_low_stock_and_reads_leave_out_ids(toolbox):
    result = json.loads(toolbox.read("search_products", {"only_low_stock": True}))
    assert result["count"] == 1 and "id" not in result["products"][0]
    assert "error" in json.loads(toolbox.read("find_documents", {"kind": "nonsense"}))


def test_help_search_finds_the_right_page():
    index = HelpIndex()
    assert index.search("when are payment reminders sent")[0].source == "collections.md"
    assert index.search("credit note dispute escalate")[0].source == "disputes.md"
    assert index.search("qwerty zzz") == []


def test_tool_calls_written_as_text_are_repaired():
    tagged = repair_tool_calls(AIMessage(content='<tool_call>{"name": "get_receivables", "arguments": '
                                                 '{"only_overdue": true}}</tool_call>'))
    assert tagged.tool_calls[0]["name"] == "get_receivables" and tagged.tool_calls[0]["args"] == {"only_overdue": True}
    bare = repair_tool_calls(AIMessage(content='{"name": "search_help", "arguments": {"query": "x"}}'))
    assert bare.tool_calls[0]["name"] == "search_help"
    plain = repair_tool_calls(AIMessage(content="Here is {an} answer."))
    assert plain.tool_calls == [] and plain.content == "Here is {an} answer."
