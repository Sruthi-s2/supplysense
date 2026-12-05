"""The partner API through the real app (rolled back): keys, orders from a customer's system, invoices from a
supplier's system, idempotency and the audit log.

Story: Blue Door Cafe (a customer of Ember Roasters, not on SupplySense) sends orders from its own till system.
Dairy Fresh Co (a supplier of Corner Cup Cafes, not on SupplySense) sends its invoices from its own system.
Everything they send waits for a person: Sales accepts the order, AP approves the invoice.
"""

from contextlib import contextmanager

import pytest
from sqlalchemy import text

from app.modules.partner_api import audit
from tests.db.test_catalogue_api import product
from tests.db.test_payables_api import (  # noqa: F401  (fixtures)
    add_partner,
    as_person,
    base,
    client,
    ok,
    sent_po,
    setup,
)
from app.shared.tenancy import set_tenant_context

pytestmark = pytest.mark.db


@pytest.fixture
def calls(connection, monkeypatch):
    """The audit log is written in its own transaction; in tests it goes into the rolled-back one."""
    @contextmanager
    def same_connection():
        yield connection
    monkeypatch.setattr(audit, "_open", same_connection)


@pytest.fixture
def world(client, setup, connection, calls):
    setup["blue_door"] = add_partner(connection, setup["ember"], "Blue Door Cafe", customer=True)
    ok(product(client, setup, "ember", "priya", "EB-1", "House espresso blend", "18.00"), 201)
    ok(product(client, setup, "ember", "priya", "EB-2", "Decaf Colombia", "19.50"), 201)
    return setup


def keys_url(demo, company, partner):
    return f"{base(demo, company)}/partners/{demo[partner]}/api-keys"


def new_key(client, demo, company, partner, person="priya"):
    return ok(client.post(keys_url(demo, company, partner), headers=as_person(demo, person, company)), 201)


def key_header(key):
    return {"X-API-Key": key["key"]}


ORDER = {"order_reference": "BD-1001", "requested_date": "2026-12-20",
         "lines": [{"sku": "EB-1", "quantity": "10"}, {"sku": "EB-2", "quantity": "4", "unit_price": "17.00"}]}


# Keys ------------------------------------------------------------------------------------

def test_an_owner_makes_a_key_that_is_shown_once_and_stored_hashed(client, world, connection):
    made = new_key(client, world, "ember", "blue_door")
    assert made["key"].startswith(f"ssk_{made['prefix']}_") and made["active"] is True
    assert made["scopes"] == ["orders:write", "read"]  # a customer sends orders and reads their status

    [listed] = ok(client.get(keys_url(world, "ember", "blue_door"), headers=as_person(world, "priya", "ember")))
    assert "key" not in listed and listed["prefix"] == made["prefix"]
    set_tenant_context(connection, company_id=world["ember"])
    stored = connection.execute(text("SELECT key_hash FROM partner_api.api_keys WHERE id = :id"),
                                {"id": made["id"]}).scalar_one()
    assert made["key"] not in stored and len(stored) == 64


def test_only_owners_and_admins_manage_keys_and_never_for_connected_partners(client, world):
    dana = as_person(world, "dana", "ember")  # sales at Ember
    assert client.post(keys_url(world, "ember", "blue_door"), headers=dana).status_code == 403
    connected = client.post(keys_url(world, "ember", "corner_at_ember"), headers=as_person(world, "priya", "ember"))
    assert connected.status_code == 422 and "connected" in connected.json()["detail"]


def test_a_new_key_replaces_the_old_one_and_revoked_keys_stop_working(client, world):
    first = new_key(client, world, "ember", "blue_door")
    second = new_key(client, world, "ember", "blue_door")
    assert client.get("/partner-api/v1/me", headers=key_header(first)).status_code == 401
    me = ok(client.get("/partner-api/v1/me", headers=key_header(second)))
    assert me == {"company": "Ember Roasters (test)", "partner": "Blue Door Cafe", "scopes": ["orders:write", "read"]}

    ok(client.post(f"{keys_url(world, 'ember', 'blue_door')}/{second['id']}/revoke",
                   headers=as_person(world, "priya", "ember")))
    refused = client.get("/partner-api/v1/me", headers=key_header(second))
    assert refused.status_code == 401 and refused.json()["detail"] == "This API key was revoked"


def test_calls_without_a_valid_key_are_refused(client, world):
    assert client.get("/partner-api/v1/me").status_code == 401
    assert client.get("/partner-api/v1/me", headers={"X-API-Key": "ssk_abc_wrong"}).status_code == 401
    made = new_key(client, world, "ember", "blue_door")
    tampered = made["key"][:-2] + ("aa" if not made["key"].endswith("aa") else "bb")
    assert client.get("/partner-api/v1/me", headers={"X-API-Key": tampered}).status_code == 401


def test_keys_of_other_companies_are_invisible(client, world, connection):
    new_key(client, world, "ember", "blue_door")
    set_tenant_context(connection, company_id=world["corner"])
    assert connection.execute(text("SELECT count(*) FROM partner_api.api_keys")).scalar_one() == 0


# Orders from a customer's system ---------------------------------------------------------

def test_an_order_from_the_customers_system_waits_for_sales(client, world):
    key = key_header(new_key(client, world, "ember", "blue_door"))
    sent = ok(client.post("/partner-api/v1/orders", json=ORDER, headers=key), 201)
    assert (sent["status"], sent["order_reference"], sent["total"]) == ("new", "BD-1001", "248.00")  # 10×18 + 4×17

    priya = as_person(world, "priya", "ember")
    [order] = [o for o in ok(client.get(f"{base(world, 'ember')}/sales-orders", headers=priya))
               if o["id"] == sent["id"]]
    assert (order["status"], order["channel"], order["customer_name"]) == ("new", "api", "Blue Door Cafe")
    detail = ok(client.get(f"{base(world, 'ember')}/sales-orders/{sent['id']}", headers=priya))
    assert [(l["description"], l["unit_price"]) for l in detail["lines"]] == [
        ("House espresso blend", "18.0000"), ("Decaf Colombia", "17.0000")]  # our list price unless they agreed one

    ok(client.post(f"{base(world, 'ember')}/sales-orders/{sent['id']}/accept", headers=as_person(world, "dana", "ember")))
    assert ok(client.get(f"/partner-api/v1/orders/{sent['id']}", headers=key))["status"] == "accepted"


def test_unknown_products_and_repeated_orders_are_refused(client, world):
    key = key_header(new_key(client, world, "ember", "blue_door"))
    unknown = client.post("/partner-api/v1/orders", headers=key,
                          json={**ORDER, "lines": [{"sku": "NOPE-9", "quantity": "1"}]})
    assert unknown.status_code == 422 and "NOPE-9" in unknown.json()["detail"]
    ok(client.post("/partner-api/v1/orders", json=ORDER, headers=key), 201)
    again = client.post("/partner-api/v1/orders", json=ORDER, headers=key)
    assert again.status_code == 409 and "BD-1001" in again.json()["detail"]


def test_a_retry_with_the_same_idempotency_key_creates_nothing_twice(client, world):
    key = key_header(new_key(client, world, "ember", "blue_door"))
    first = client.post("/partner-api/v1/orders", json=ORDER, headers={**key, "Idempotency-Key": "try-1"})
    retry = client.post("/partner-api/v1/orders", json=ORDER, headers={**key, "Idempotency-Key": "try-1"})
    assert first.status_code == retry.status_code == 201
    assert retry.json() == first.json() and retry.headers["Idempotent-Replayed"] == "true"
    orders = ok(client.get(f"{base(world, 'ember')}/sales-orders", headers=as_person(world, "priya", "ember")))
    assert [o["customer_reference"] for o in orders if o["channel"] == "api"] == ["BD-1001"]


def test_a_customer_key_cannot_send_invoices_or_read_other_partners_orders(client, world, connection):
    blue = key_header(new_key(client, world, "ember", "blue_door"))
    assert client.post("/partner-api/v1/invoices", headers=blue, json={
        "purchase_order_number": "PO-1", "invoice_number": "X", "invoice_date": "2026-12-01",
        "lines": [{"line_no": 1, "quantity": "1", "unit_price": "1"}]}).status_code == 403

    world["green"] = add_partner(connection, world["ember"], "Green Leaf Deli", customer=True)
    green = key_header(new_key(client, world, "ember", "green"))
    sent = ok(client.post("/partner-api/v1/orders", json=ORDER, headers=blue), 201)
    assert client.get(f"/partner-api/v1/orders/{sent['id']}", headers=green).status_code == 404


# Invoices from a supplier's system -------------------------------------------------------

def test_an_invoice_from_the_suppliers_system_is_matched_and_waits_for_ap(client, world):
    po = sent_po(client, world, "dairy", [("Whole milk", "20", "1.20"), ("Oat milk", "10", "2.00")])
    key = key_header(new_key(client, world, "corner", "dairy"))
    body = {"purchase_order_number": po["number"], "invoice_number": "DF-778", "invoice_date": "2026-12-03",
            "lines": [{"line_no": 1, "quantity": "20", "unit_price": "1.20"}]}
    sent = ok(client.post("/partner-api/v1/invoices", json=body, headers=key), 201)
    assert (sent["status"], sent["invoice_number"], sent["invoice_total"]) == ("in_review", "DF-778", "24.00")

    maya = as_person(world, "maya", "corner")
    [invoice] = [i for i in ok(client.get(f"{base(world, 'corner')}/supplier-invoices", headers=maya))
                 if i["id"] == sent["id"]]
    assert (invoice["channel"], invoice["status"], invoice["due_date"]) == ("api", "exception", "2026-12-17")
    # exception: nothing has been received yet, so nothing is payable; AP still decides.

    again = client.post("/partner-api/v1/invoices", json=body, headers=key)
    assert again.status_code == 409


def test_an_invoice_only_for_our_purchase_orders_to_that_supplier(client, world, connection):
    ember_po = sent_po(client, world, "ember_at_corner", [("Espresso blend", "5", "12.50")])
    key = key_header(new_key(client, world, "corner", "dairy"))
    body = {"invoice_number": "DF-1", "invoice_date": "2026-12-03",
            "lines": [{"line_no": 1, "quantity": "1", "unit_price": "1"}]}
    for number in ("PO-1999-9999", ember_po["number"]):  # unknown, and one sent to someone else
        refused = client.post("/partner-api/v1/invoices", json={**body, "purchase_order_number": number}, headers=key)
        assert refused.status_code == 404


# Audit log -------------------------------------------------------------------------------

def test_every_call_with_a_key_is_recorded_even_when_refused(client, world):
    key = key_header(new_key(client, world, "ember", "blue_door"))
    ok(client.post("/partner-api/v1/orders", json=ORDER, headers=key), 201)
    assert client.post("/partner-api/v1/orders", json=ORDER, headers=key).status_code == 409
    calls = ok(client.get(f"{keys_url(world, 'ember', 'blue_door')}/calls", headers=as_person(world, "priya", "ember")))
    assert [(c["method"], c["path"], c["status_code"]) for c in calls] == [
        ("POST", "/partner-api/v1/orders", 409), ("POST", "/partner-api/v1/orders", 201)]


# Where documents came from ------------------------------------------------------------------

def test_documents_show_where_they_came_from(client, world):
    priya = as_person(world, "priya", "ember")
    lines = [{"description": "Espresso", "quantity": "1", "unit_price": "10"}]
    typed = ok(client.post(f"{base(world, 'ember')}/sales-orders", headers=priya,
                           json={"partner_id": str(world["blue_door"]), "lines": lines}), 201)
    mailed = ok(client.post(f"{base(world, 'ember')}/sales-orders", headers=priya,
                            json={"partner_id": str(world["blue_door"]), "lines": lines, "channel": "email"}), 201)
    assert (typed["channel"], mailed["channel"]) == ("manual", "email")
    refused = client.post(f"{base(world, 'ember')}/sales-orders", headers=priya,
                          json={"partner_id": str(world["blue_door"]), "lines": lines, "channel": "api"})
    assert refused.status_code == 422  # only the partner API itself makes api orders


# What the partner's system can look up (used by the partner demo page) ----------------------

def test_a_customer_sees_our_products_and_its_own_orders(client, world):
    key = key_header(new_key(client, world, "ember", "blue_door"))
    products = ok(client.get("/partner-api/v1/products", headers=key))
    assert [(p["sku"], p["name"], p["unit_price"]) for p in products] == [
        ("EB-1", "House espresso blend", "18.0000"), ("EB-2", "Decaf Colombia", "19.5000")]
    sent = ok(client.post("/partner-api/v1/orders", json=ORDER, headers=key), 201)
    assert [o["id"] for o in ok(client.get("/partner-api/v1/orders", headers=key))] == [sent["id"]]
    assert client.get("/partner-api/v1/purchase-orders", headers=key).status_code == 403  # not a supplier


def test_a_supplier_sees_only_our_open_purchase_orders_to_it(client, world):
    dairy_po = sent_po(client, world, "dairy", [("Whole milk", "20", "1.20"), ("Oat milk", "10", "2.00")])
    sent_po(client, world, "ember_at_corner", [("Espresso blend", "5", "12.50")])  # to someone else
    key = key_header(new_key(client, world, "corner", "dairy"))
    [po] = ok(client.get("/partner-api/v1/purchase-orders", headers=key))
    assert po["number"] == dairy_po["number"]
    assert [(l["line_no"], l["description"], l["quantity"]) for l in po["lines"]] == [
        (1, "Whole milk", "20.000"), (2, "Oat milk", "10.000")]
    assert client.get("/partner-api/v1/products", headers=key).status_code == 403  # not a customer
    assert ok(client.get("/partner-api/v1/invoices", headers=key)) == []
