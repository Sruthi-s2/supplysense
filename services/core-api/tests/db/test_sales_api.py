"""Sales endpoints through the real app, with test tokens and the real database (rolled back).

The main story: Corner Cup Cafes (buyer) sends a PO to Ember Roasters (connected supplier). It arrives at Ember
as a new sales order; Ember accepts, ships and invoices it, and Corner Cup's PO shows each step.
"""

import uuid
from datetime import date, timedelta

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
    """Maya can also buy at Corner Cup; Dana sells at Ember; the two companies are connected both ways."""
    add_role(connection, demo["corner"], demo["maya"], "buyer")
    add_role(connection, demo["ember"], demo["dana"], "sales")
    demo["ember_at_corner"] = add_partner(connection, demo["corner"], "Ember Roasters", supplier=True,
                                          linked=demo["ember"])
    demo["corner_at_ember"] = add_partner(connection, demo["ember"], "Corner Cup Cafes", customer=True,
                                          linked=demo["corner"], terms=14)
    demo["blue_door"] = add_partner(connection, demo["ember"], "Blue Door Cafe", customer=True)  # offline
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


def send_po(client, demo, lines=(("Ethiopia espresso blend", "40", "12.50"),)):
    """Maya creates, submits and sends a PO to Ember. Returns the sent PO."""
    maya = as_person(demo, "maya", "corner")
    body = {"partner_id": str(demo["ember_at_corner"]), "expected_date": "2026-12-20", "notes": "Back door",
            "lines": [{"description": d, "quantity": q, "unit": "kg", "unit_price": p} for d, q, p in lines]}
    po = ok(client.post(f"{base(demo, 'corner')}/purchase-orders", json=body, headers=maya), 201)
    ok(client.post(f"{base(demo, 'corner')}/purchase-orders/{po['id']}/submit", headers=maya))
    return ok(client.post(f"{base(demo, 'corner')}/purchase-orders/{po['id']}/send", headers=maya))


def ember_orders(client, demo):
    return ok(client.get(f"{base(demo, 'ember')}/sales-orders", headers=as_person(demo, "priya", "ember")))


def corner_po(client, demo, po_id):
    return ok(client.get(f"{base(demo, 'corner')}/purchase-orders/{po_id}", headers=as_person(demo, "maya", "corner")))


def test_a_sent_po_arrives_as_the_suppliers_new_sales_order(client, setup):
    po = send_po(client, setup)
    assert po["status"] == "sent" and po["supplier_status"] == "new"

    [order] = ember_orders(client, setup)
    assert order["status"] == "new" and order["connected"] is True
    assert order["customer_name"] == "Corner Cup Cafes" and order["customer_reference"] == po["number"]
    assert order["total"] == "500.00" and order["requested_date"] == "2026-12-20"

    detail = ok(client.get(f"{base(setup, 'ember')}/sales-orders/{order['id']}",
                           headers=as_person(setup, "priya", "ember")))
    assert [(line["description"], line["quantity"]) for line in detail["lines"]] == [("Ethiopia espresso blend", "40.000")]


def test_accept_ship_invoice_and_the_buyer_sees_each_step(client, setup):
    po = send_po(client, setup)
    [order] = ember_orders(client, setup)
    dana, priya = as_person(setup, "dana", "ember"), as_person(setup, "priya", "ember")
    so = f"{base(setup, 'ember')}/sales-orders/{order['id']}"

    assert ok(client.post(f"{so}/accept", headers=dana))["status"] == "accepted"
    assert corner_po(client, setup, po["id"])["supplier_status"] == "accepted"

    assert ok(client.post(f"{so}/ship", headers=dana))["status"] == "shipped"
    shipped_po = corner_po(client, setup, po["id"])
    assert shipped_po["supplier_status"] == "shipped" and shipped_po["status"] == "sent"  # not received yet

    invoice = ok(client.post(f"{so}/invoice", headers=priya), 201)
    assert invoice["status"] == "draft" and invoice["total"] == "500.00"
    assert invoice["due_date"] == (date.fromisoformat(invoice["invoice_date"]) + timedelta(days=14)).isoformat()
    assert invoice["customer_reference"] == po["number"] and invoice["sales_order_number"] == order["number"]

    issued = ok(client.post(f"{base(setup, 'ember')}/customer-invoices/{invoice['id']}/issue", headers=priya))
    assert issued["status"] == "issued" and issued["number"].startswith("INV-")
    assert ok(client.get(so, headers=priya))["status"] == "invoiced"
    assert corner_po(client, setup, po["id"])["supplier_status"] == "invoiced"


def test_rejecting_tells_the_buyer_who_can_then_cancel(client, setup):
    po = send_po(client, setup)
    [order] = ember_orders(client, setup)
    rejected = ok(client.post(f"{base(setup, 'ember')}/sales-orders/{order['id']}/reject",
                              json={"reason": "Out of this blend until January"},
                              headers=as_person(setup, "dana", "ember")))
    assert rejected["status"] == "rejected" and rejected["rejection_reason"] == "Out of this blend until January"
    assert corner_po(client, setup, po["id"])["supplier_status"] == "rejected"

    cancelled = ok(client.post(f"{base(setup, 'corner')}/purchase-orders/{po['id']}/cancel",
                               headers=as_person(setup, "maya", "corner")))
    assert cancelled["status"] == "cancelled"


def test_buyer_cancelling_cancels_the_order_unless_it_has_shipped(client, setup):
    maya, dana = as_person(setup, "maya", "corner"), as_person(setup, "dana", "ember")
    first, second = send_po(client, setup), send_po(client, setup)
    orders = {o["customer_reference"]: o for o in ember_orders(client, setup)}

    ok(client.post(f"{base(setup, 'corner')}/purchase-orders/{first['id']}/cancel", headers=maya))
    assert orders[first["number"]]["id"] and ok(client.get(
        f"{base(setup, 'ember')}/sales-orders/{orders[first['number']]['id']}", headers=dana))["status"] == "cancelled"

    so = f"{base(setup, 'ember')}/sales-orders/{orders[second['number']]['id']}"
    ok(client.post(f"{so}/accept", headers=dana))
    ok(client.post(f"{so}/ship", headers=dana))
    refused = client.post(f"{base(setup, 'corner')}/purchase-orders/{second['id']}/cancel", headers=maya)
    assert refused.status_code == 409 and "already shipped" in refused.json()["detail"]


def test_send_is_refused_if_the_supplier_has_not_set_up_the_buyer_as_a_customer(client, setup, connection):
    set_tenant_context(connection, company_id=setup["ember"])
    connection.execute(text("UPDATE partners.partners SET is_customer = false, is_supplier = true WHERE id = :id"),
                       {"id": setup["corner_at_ember"]})
    maya = as_person(setup, "maya", "corner")
    body = {"partner_id": str(setup["ember_at_corner"]),
            "lines": [{"description": "Beans", "quantity": "1", "unit": "kg", "unit_price": "10"}]}
    po = ok(client.post(f"{base(setup, 'corner')}/purchase-orders", json=body, headers=maya), 201)
    ok(client.post(f"{base(setup, 'corner')}/purchase-orders/{po['id']}/submit", headers=maya))
    refused = client.post(f"{base(setup, 'corner')}/purchase-orders/{po['id']}/send", headers=maya)
    assert refused.status_code == 409 and "customer" in refused.json()["detail"]
    assert corner_po(client, setup, po["id"])["status"] == "approved"  # nothing changed


def test_manual_order_for_an_offline_customer_starts_accepted(client, setup):
    dana = as_person(setup, "dana", "ember")
    body = {"partner_id": str(setup["blue_door"]), "customer_reference": "Phone order 12/1",
            "lines": [{"description": "House blend", "quantity": "10", "unit": "kg", "unit_price": "11"}]}
    order = ok(client.post(f"{base(setup, 'ember')}/sales-orders", json=body, headers=dana), 201)
    assert order["status"] == "accepted" and order["connected"] is False and order["total"] == "110.00"

    body["partner_id"] = str(setup["corner_at_ember"])
    refused = client.post(f"{base(setup, 'ember')}/sales-orders", json=body, headers=dana)
    assert refused.status_code == 422 and "connected" in refused.json()["detail"]


def test_an_order_is_invoiced_once_and_cancelling_the_invoice_reopens_it(client, setup):
    dana, priya = as_person(setup, "dana", "ember"), as_person(setup, "priya", "ember")
    body = {"partner_id": str(setup["blue_door"]),
            "lines": [{"description": "House blend", "quantity": "10", "unit": "kg", "unit_price": "11"}]}
    order = ok(client.post(f"{base(setup, 'ember')}/sales-orders", json=body, headers=dana), 201)
    so = f"{base(setup, 'ember')}/sales-orders/{order['id']}"

    assert client.post(f"{so}/invoice", headers=priya).status_code == 409  # not shipped yet
    ok(client.post(f"{so}/ship", headers=dana))
    invoice = ok(client.post(f"{so}/invoice", headers=priya), 201)
    assert client.post(f"{so}/invoice", headers=priya).status_code == 409  # already has one

    invoices = f"{base(setup, 'ember')}/customer-invoices"
    ok(client.post(f"{invoices}/{invoice['id']}/issue", headers=priya))
    ok(client.post(f"{invoices}/{invoice['id']}/cancel", headers=priya))
    assert ok(client.get(so, headers=priya))["status"] == "shipped"
    assert ok(client.post(f"{so}/invoice", headers=priya), 201)["number"] != invoice["number"]
    assert [i["status"] for i in ok(client.get(f"{invoices}?status=cancelled", headers=priya))] == ["cancelled"]


def test_roles_are_checked(client, setup, connection):
    add_role(connection, setup["ember"], setup["maya"], "viewer")  # Maya can look at Ember, not act
    send_po(client, setup)
    [order] = ember_orders(client, setup)
    so = f"{base(setup, 'ember')}/sales-orders/{order['id']}"
    viewer = as_person(setup, "maya", "ember")

    assert client.get(so, headers=viewer).status_code == 200
    assert client.post(f"{so}/accept", headers=viewer).status_code == 403
    ok(client.post(f"{so}/accept", headers=as_person(setup, "dana", "ember")))
    ok(client.post(f"{so}/ship", headers=as_person(setup, "dana", "ember")))
    assert client.post(f"{so}/invoice", headers=viewer).status_code == 403


def test_the_buyer_cannot_see_the_suppliers_sales_orders(client, setup):
    send_po(client, setup)
    assert ok(client.get(f"{base(setup, 'corner')}/sales-orders", headers=as_person(setup, "maya", "corner"))) == []
