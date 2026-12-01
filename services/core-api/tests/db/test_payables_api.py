"""Supplier invoices and the three-way match through the real app (rolled back).

Story: Ember Roasters invoices Corner Cup Cafes through SupplySense; the invoice arrives in Corner Cup's
supplier invoices and is matched against what Corner Cup has actually received. Corner Cup also types in a
bill from Dairy Fresh Co, an offline supplier.
"""

import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from app.shared.auth import get_token_verifier
from app.shared.db import get_connection
from app.shared.tenancy import set_tenant_context
from tests.tokens import bearer, make_token, verifier_for_tests

pytestmark = pytest.mark.db


@pytest.fixture
def client(connection):
    app.dependency_overrides[get_token_verifier] = verifier_for_tests
    app.dependency_overrides[get_connection] = lambda: connection
    yield TestClient(app)
    app.dependency_overrides.clear()


def add_role(connection, company_id, user_id, role):
    set_tenant_context(connection, company_id=company_id)
    connection.execute(text("INSERT INTO companies.memberships (company_id, user_id, role) VALUES (:c, :u, :r)"),
                       {"c": company_id, "u": user_id, "r": role})


def add_partner(connection, company_id, name, *, customer=False, supplier=False, linked=None, terms=30):
    set_tenant_context(connection, company_id=company_id)
    return connection.execute(
        text("INSERT INTO partners.partners (company_id, name, is_customer, is_supplier, linked_company_id, "
             "connection_status, payment_terms_days) VALUES (:c, :n, :cu, :su, :l, :s, :t) RETURNING id"),
        {"c": company_id, "n": name, "cu": customer, "su": supplier, "l": linked,
         "s": "connected" if linked else "offline", "t": terms},
    ).scalar_one()


@pytest.fixture
def setup(connection, demo):
    """Maya buys and pays at Corner Cup (AP limit 1000 from the demo fixture); Priya is also admin there."""
    add_role(connection, demo["corner"], demo["maya"], "buyer")
    add_role(connection, demo["corner"], demo["priya"], "admin")
    add_role(connection, demo["ember"], demo["dana"], "sales")
    demo["ember_at_corner"] = add_partner(connection, demo["corner"], "Ember Roasters", supplier=True,
                                          linked=demo["ember"])
    demo["corner_at_ember"] = add_partner(connection, demo["ember"], "Corner Cup Cafes", customer=True,
                                          linked=demo["corner"], terms=14)
    demo["dairy"] = add_partner(connection, demo["corner"], "Dairy Fresh Co", supplier=True, terms=14)
    return demo


def as_person(demo, person, *companies):
    token = make_token(demo[person], organizations=[demo[f"alias_{c}"] for c in companies],
                       email=f"{person}-{uuid.uuid4().hex[:6]}@test.example", preferred_username=person)
    return bearer(token)


def base(demo, company):
    return f"/companies/{demo[f'alias_{company}']}"


def ok(response, code=200):
    assert response.status_code == code, response.text
    return response.json()


def sent_po(client, demo, partner, lines):
    maya = as_person(demo, "maya", "corner")
    body = {"partner_id": str(demo[partner]),
            "lines": [{"description": d, "quantity": q, "unit": "kg", "unit_price": p} for d, q, p in lines]}
    po = ok(client.post(f"{base(demo, 'corner')}/purchase-orders", json=body, headers=maya), 201)
    ok(client.post(f"{base(demo, 'corner')}/purchase-orders/{po['id']}/submit", headers=as_person(demo, "priya", "corner")))
    return ok(client.post(f"{base(demo, 'corner')}/purchase-orders/{po['id']}/send", headers=maya))


def receive(client, demo, po, *quantities):
    lines = [{"purchase_order_line_id": line["id"], "quantity": q} for line, q in zip(po["lines"], quantities) if q]
    return ok(client.post(f"{base(demo, 'corner')}/purchase-orders/{po['id']}/receipts", json={"lines": lines},
                          headers=as_person(demo, "maya", "corner")), 201)


def ember_invoices_po(client, demo, po):
    """Ember accepts, ships and issues an invoice for Corner Cup's PO. Returns Ember's issued invoice."""
    dana, priya = as_person(demo, "dana", "ember"), as_person(demo, "priya", "ember")
    [order] = [o for o in ok(client.get(f"{base(demo, 'ember')}/sales-orders", headers=priya))
               if o["customer_reference"] == po["number"]]
    so = f"{base(demo, 'ember')}/sales-orders/{order['id']}"
    ok(client.post(f"{so}/accept", headers=dana))
    ok(client.post(f"{so}/ship", headers=dana))
    invoice = ok(client.post(f"{so}/invoice", headers=priya), 201)
    return ok(client.post(f"{base(demo, 'ember')}/customer-invoices/{invoice['id']}/issue", headers=priya))


def corner_invoices(client, demo):
    return ok(client.get(f"{base(demo, 'corner')}/supplier-invoices", headers=as_person(demo, "maya", "corner")))


def si(demo, invoice_id, action=""):
    return f"{base(demo, 'corner')}/supplier-invoices/{invoice_id}{action}"


def test_a_connected_invoice_arrives_and_pays_only_what_was_received(client, setup):
    maya = as_person(setup, "maya", "corner")
    po = sent_po(client, setup, "ember_at_corner", [("Espresso blend", "40", "12.50")])
    issued = ember_invoices_po(client, setup, po)

    [arrived] = corner_invoices(client, setup)
    assert arrived["supplier_invoice_number"] == issued["number"] and arrived["connected"] is True
    assert arrived["purchase_order_number"] == po["number"] and arrived["due_date"] == issued["due_date"]
    assert (arrived["status"], arrived["invoice_total"], arrived["payable_total"]) == ("exception", "500.00", "0.00")

    receive(client, setup, po, "38")  # 2 kg short: the invoice is matched again by itself
    invoice = ok(client.get(si(setup, arrived["id"]), headers=maya))
    [line] = invoice["lines"]
    assert (invoice["status"], invoice["payable_total"]) == ("exception", "475.00")
    assert (line["match_status"], line["matched_quantity"]) == ("not_received", "38.000")

    ok(client.post(si(setup, arrived["id"], "/approve"), headers=maya))
    paid = ok(client.post(si(setup, arrived["id"], "/pay"), headers=maya))
    assert (paid["status"], paid["paid_amount"]) == ("paid", "475.00")

    at_ember = ok(client.get(f"{base(setup, 'ember')}/customer-invoices/{issued['id']}",
                             headers=as_person(setup, "priya", "ember")))
    assert (at_ember["status"], at_ember["paid_amount"], at_ember["total"]) == ("paid", "475.00", "500.00")


def test_a_full_delivery_matches_cleanly(client, setup):
    po = sent_po(client, setup, "ember_at_corner", [("Espresso blend", "40", "12.50")])
    receive(client, setup, po, "40")
    ember_invoices_po(client, setup, po)
    [arrived] = corner_invoices(client, setup)
    assert (arrived["status"], arrived["payable_total"]) == ("matched", "500.00")


def test_typed_in_invoice_checks_price_tolerance(client, setup, connection):
    maya = as_person(setup, "maya", "corner")
    po = sent_po(client, setup, "dairy", [("Whole milk", "100", "1.10"), ("Oat milk", "50", "2.40")])
    receive(client, setup, po, "100", "50")
    body = {"purchase_order_id": po["id"], "supplier_invoice_number": "DF-7781", "invoice_date": "2026-11-20",
            "lines": [{"purchase_order_line_id": po["lines"][0]["id"], "quantity": "100", "unit_price": "1.12"},
                      {"purchase_order_line_id": po["lines"][1]["id"], "quantity": "50", "unit_price": "2.55"}]}
    invoice = ok(client.post(f"{base(setup, 'corner')}/supplier-invoices", json=body, headers=maya), 201)
    assert invoice["due_date"] == "2026-12-04"  # 14 days' terms
    assert [line["match_status"] for line in invoice["lines"]] == ["matched", "price_over"]  # +1.8% ok, +6.25% not
    assert (invoice["status"], invoice["invoice_total"], invoice["payable_total"]) == ("exception", "239.50", "232.00")

    again = client.post(f"{base(setup, 'corner')}/supplier-invoices", json=body, headers=maya)
    assert again.status_code == 409 and "already recorded" in again.json()["detail"]

    set_tolerance(connection, setup, percent=10)
    rechecked = ok(client.post(si(setup, invoice["id"], "/recheck"), headers=maya))
    assert (rechecked["status"], rechecked["payable_total"]) == ("matched", "239.50")


def set_tolerance(connection, demo, percent):
    """Corner Cup raises its AP price tolerance (a role setting)."""
    set_tenant_context(connection, company_id=demo["corner"])
    connection.execute(text("INSERT INTO companies.role_settings (company_id, role, setting, value) "
                            "VALUES (:c, 'ap', 'price_tolerance_percent', :v)"),
                       {"c": demo["corner"], "v": json.dumps({"percent": percent})})


def test_the_same_received_goods_are_not_paid_twice(client, setup):
    maya = as_person(setup, "maya", "corner")
    po = sent_po(client, setup, "dairy", [("Whole milk", "100", "1.10")])
    receive(client, setup, po, "100")
    url = f"{base(setup, 'corner')}/supplier-invoices"
    line = {"purchase_order_line_id": po["lines"][0]["id"], "quantity": "100", "unit_price": "1.10"}
    first = ok(client.post(url, json={"purchase_order_id": po["id"], "supplier_invoice_number": "A-1",
                                      "invoice_date": "2026-11-20", "lines": [line]}, headers=maya), 201)
    second = ok(client.post(url, json={"purchase_order_id": po["id"], "supplier_invoice_number": "A-2",
                                       "invoice_date": "2026-11-21", "lines": [line]}, headers=maya), 201)
    assert (first["status"], second["status"], second["payable_total"]) == ("matched", "exception", "0.00")


def test_approval_above_the_ap_limit_needs_an_owner_or_admin(client, setup):
    po = sent_po(client, setup, "dairy", [("Espresso machine service", "1", "1500.00")])
    receive(client, setup, po, "1")
    invoice = ok(client.post(f"{base(setup, 'corner')}/supplier-invoices", headers=as_person(setup, "maya", "corner"),
                             json={"purchase_order_id": po["id"], "supplier_invoice_number": "S-1", "invoice_date": "2026-11-20",
                                   "lines": [{"purchase_order_line_id": po["lines"][0]["id"], "quantity": "1",
                                              "unit_price": "1500"}]}), 201)
    refused = client.post(si(setup, invoice["id"], "/approve"), headers=as_person(setup, "maya", "corner"))
    assert refused.status_code == 403 and "1,000.00" in refused.json()["detail"]
    approved = ok(client.post(si(setup, invoice["id"], "/approve"), headers=as_person(setup, "priya", "corner")))
    assert approved["status"] == "approved"


def test_the_seller_can_withdraw_an_invoice_until_it_is_paid(client, setup):
    priya_ember = as_person(setup, "priya", "ember")
    po = sent_po(client, setup, "ember_at_corner", [("Espresso blend", "10", "12.50")])
    receive(client, setup, po, "10")
    issued = ember_invoices_po(client, setup, po)
    ok(client.post(f"{base(setup, 'ember')}/customer-invoices/{issued['id']}/cancel", headers=priya_ember))
    [withdrawn] = corner_invoices(client, setup)
    assert withdrawn["status"] == "cancelled"

    so_id = issued["sales_order_id"]
    again = ok(client.post(f"{base(setup, 'ember')}/sales-orders/{so_id}/invoice", headers=priya_ember), 201)
    ok(client.post(f"{base(setup, 'ember')}/customer-invoices/{again['id']}/issue", headers=priya_ember))
    current = next(i for i in corner_invoices(client, setup) if i["status"] != "cancelled")
    maya = as_person(setup, "maya", "corner")
    ok(client.post(si(setup, current["id"], "/approve"), headers=maya))
    ok(client.post(si(setup, current["id"], "/pay"), headers=maya))
    refused = client.post(f"{base(setup, 'ember')}/customer-invoices/{again['id']}/cancel", headers=priya_ember)
    assert refused.status_code == 409


def test_only_ap_owner_or_admin_act_and_other_companies_see_nothing(client, setup, connection):
    po = sent_po(client, setup, "ember_at_corner", [("Espresso blend", "10", "12.50")])
    ember_invoices_po(client, setup, po)
    [invoice] = corner_invoices(client, setup)

    setup["vic"] = uuid.uuid4()
    connection.execute(text("INSERT INTO companies.users (id, email, display_name) VALUES (:id, :e, 'Vic')"),
                       {"id": setup["vic"], "e": f"vic-{setup['vic']}@test.example"})
    add_role(connection, setup["corner"], setup["vic"], "viewer")
    viewer = as_person(setup, "vic", "corner")
    assert client.get(si(setup, invoice["id"]), headers=viewer).status_code == 200
    assert client.post(si(setup, invoice["id"], "/reject"), json={"reason": "x"}, headers=viewer).status_code == 403

    rejected = ok(client.post(si(setup, invoice["id"], "/reject"), json={"reason": "Wrong blend delivered"},
                              headers=as_person(setup, "dana", "corner")))
    assert (rejected["status"], rejected["rejection_reason"]) == ("rejected", "Wrong blend delivered")
    assert ok(client.get(f"{base(setup, 'ember')}/supplier-invoices", headers=as_person(setup, "priya", "ember"))) == []
