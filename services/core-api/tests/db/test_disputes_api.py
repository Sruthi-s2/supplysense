"""Disputes between Corner Cup Cafes (buyer) and Ember Roasters (connected seller), through the real app (rolled back)."""

import pytest

from tests.db.test_payables_api import (  # noqa: F401  (client and setup are fixtures)
    as_person,
    base,
    client,
    corner_invoices,
    ember_invoices_po,
    ok,
    receive,
    sent_po,
    setup,
    si,
)

pytestmark = pytest.mark.db


def disputed_invoice(client, demo, quantity="30", price="18.50", received="28"):
    """Corner Cup orders, receives part, Ember invoices it all. Returns Corner Cup's supplier invoice."""
    po = sent_po(client, demo, "ember_at_corner", [("Holiday blend", quantity, price)])
    receive(client, demo, po, received)
    issued = ember_invoices_po(client, demo, po)
    [invoice] = corner_invoices(client, demo)
    return invoice, issued


def raise_it(client, demo, invoice, amount="37.00", person="maya"):
    body = {"supplier_invoice_id": invoice["id"], "reason": "short_delivery",
            "description": "Only 28 of 30 bags arrived", "claimed_amount": amount}
    return client.post(f"{base(demo, 'corner')}/disputes", json=body, headers=as_person(demo, person, "corner"))


def url(demo, dispute, action="", company="corner"):
    return f"{base(demo, company)}/disputes/{dispute['id']}{action}"


def test_short_delivery_is_settled_with_a_credit_on_both_invoices(client, setup):
    maya, dana = as_person(setup, "maya", "corner"), as_person(setup, "dana", "ember")
    invoice, issued = disputed_invoice(client, setup)
    assert (invoice["status"], invoice["payable_total"]) == ("exception", "518.00")

    dispute = ok(raise_it(client, setup, invoice), 201)
    assert (dispute["status"], dispute["side"], dispute["waiting_for"]) == ("open", "buyer", "seller")
    assert dispute["number"].startswith("DSP-") and dispute["other_company"] == "Ember Roasters"
    blocked = client.post(si(setup, invoice["id"], "/approve"), headers=maya)
    assert blocked.status_code == 409 and "in progress" in blocked.json()["detail"]

    [at_ember] = ok(client.get(f"{base(setup, 'ember')}/disputes", headers=dana))
    assert (at_ember["side"], at_ember["invoice_number"], at_ember["other_company"]) == \
        ("seller", issued["number"], "Corner Cup Cafes (test)")
    proposed = ok(client.post(url(setup, dispute, "/propose", "ember"), headers=dana,
                              json={"credit": "37.00", "message": "Sorry — credit for the 2 missing bags"}))
    assert (proposed["status"], proposed["proposed_credit"], proposed["waiting_for"]) == ("proposed", "37.00", "buyer")

    resolved = ok(client.post(url(setup, dispute, "/accept"), json={}, headers=maya))
    assert (resolved["status"], resolved["agreed_credit"]) == ("resolved", "37.00")
    assert [e["kind"] for e in resolved["events"]] == ["raised", "proposal", "accepted"]
    assert [e["side"] for e in resolved["events"]] == ["buyer", "seller", "buyer"]

    after = ok(client.get(si(setup, invoice["id"]), headers=maya))
    assert (after["status"], after["credited_amount"], after["amount_to_pay"]) == ("matched", "37.00", "518.00")
    assert after["dispute"]["status"] == "resolved"
    ok(client.post(si(setup, invoice["id"], "/approve"), headers=maya))
    ok(client.post(si(setup, invoice["id"], "/pay"), headers=maya))
    seller_copy = ok(client.get(f"{base(setup, 'ember')}/customer-invoices/{issued['id']}", headers=dana))
    assert (seller_copy["status"], seller_copy["credit_amount"], seller_copy["paid_amount"]) == ("paid", "37.00", "518.00")


def test_decline_sends_it_back_and_the_buyer_can_withdraw(client, setup):
    maya, dana = as_person(setup, "maya", "corner"), as_person(setup, "dana", "ember")
    invoice, _ = disputed_invoice(client, setup)
    dispute = ok(raise_it(client, setup, invoice), 201)
    ok(client.post(url(setup, dispute, "/propose", "ember"), json={"credit": "0", "message": "They were sent"}, headers=dana))
    declined = ok(client.post(url(setup, dispute, "/decline"), json={"message": "Delivery note says 28"}, headers=maya))
    assert (declined["status"], declined["proposed_credit"]) == ("open", None)

    assert client.post(url(setup, dispute, "/accept"), json={}, headers=maya).status_code == 409  # nothing proposed
    assert client.post(url(setup, dispute, "/propose"), headers=maya,
                       json={"credit": "1", "message": "x"}).status_code == 403  # the buyer cannot propose
    withdrawn = ok(client.post(url(setup, dispute, "/withdraw"), json={"message": "Found the bags"}, headers=maya))
    assert withdrawn["status"] == "withdrawn"
    assert ok(raise_it(client, setup, invoice), 201)["status"] == "open"  # a new one may be raised


def test_one_dispute_at_a_time_and_only_for_connected_invoices(client, setup):
    invoice, _ = disputed_invoice(client, setup)
    ok(raise_it(client, setup, invoice), 201)
    again = raise_it(client, setup, invoice)
    assert again.status_code == 409 and "already in progress" in again.json()["detail"]

    po = sent_po(client, setup, "dairy", [("Whole milk", "10", "1.10")])
    receive(client, setup, po, "10")
    offline = ok(client.post(f"{base(setup, 'corner')}/supplier-invoices", headers=as_person(setup, "maya", "corner"),
                             json={"purchase_order_id": po["id"], "supplier_invoice_number": "D-1",
                                   "invoice_date": "2026-11-20",
                                   "lines": [{"purchase_order_line_id": po["lines"][0]["id"], "quantity": "10",
                                              "unit_price": "1.10"}]}), 201)
    refused = raise_it(client, setup, offline, amount="1.00")
    assert refused.status_code == 422 and "not connected" in refused.json()["detail"]


def test_large_credits_and_escalated_disputes_need_owners(client, setup):
    maya, dana = as_person(setup, "maya", "corner"), as_person(setup, "dana", "ember")
    invoice, _ = disputed_invoice(client, setup, quantity="40", price="20.00", received="40")
    dispute = ok(raise_it(client, setup, invoice, amount="600.00"), 201)

    too_big = client.post(url(setup, dispute, "/propose", "ember"), json={"credit": "600", "message": "ok"}, headers=dana)
    assert too_big.status_code == 403 and "500.00" in too_big.json()["detail"]

    escalated = ok(client.post(url(setup, dispute, "/escalate", "ember"), json={"message": "Needs Priya"}, headers=dana))
    assert escalated["escalated"] is True
    assert client.post(url(setup, dispute, "/propose", "ember"), headers=dana,
                       json={"credit": "100", "message": "x"}).status_code == 403  # escalated: owners only
    ok(client.post(url(setup, dispute, "/comments", "ember"), json={"message": "Priya will reply"}, headers=dana))
    ok(client.post(url(setup, dispute, "/propose", "ember"), headers=as_person(setup, "priya", "ember"),
                   json={"credit": "600", "message": "Agreed, our quality issue"}))
    assert client.post(url(setup, dispute, "/accept"), json={}, headers=maya).status_code == 403  # Maya is AP only
    resolved = ok(client.post(url(setup, dispute, "/accept"), json={}, headers=as_person(setup, "priya", "corner")))
    assert (resolved["status"], resolved["agreed_credit"]) == ("resolved", "600.00")
