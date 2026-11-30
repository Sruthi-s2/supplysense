"""Purchase order endpoints through the real app, with test tokens and the real database (rolled back)."""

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


@pytest.fixture
def leo(connection, demo):
    """Leo, a buyer at Ember Roasters (the shared demo fixture has no buyer)."""
    leo_id = uuid.uuid4()
    connection.execute(text("INSERT INTO companies.users (id, email, display_name) VALUES (:id, :e, 'Leo')"),
                       {"id": leo_id, "e": f"leo-{leo_id}@test.example"})
    set_tenant_context(connection, company_id=demo["ember"])
    connection.execute(text("INSERT INTO companies.memberships (company_id, user_id, role) VALUES (:c, :u, 'buyer')"),
                       {"c": demo["ember"], "u": leo_id})
    demo["leo"] = leo_id
    return leo_id


def as_person(demo, person, *companies):
    token = make_token(demo[person], organizations=[demo[f"alias_{c}"] for c in companies],
                       email=f"{person}-{uuid.uuid4().hex[:6]}@test.example", preferred_username=person)
    return bearer(token)


def url(demo, rest="", company="ember"):
    return f"/companies/{demo[f'alias_{company}']}/purchase-orders{rest}"


@pytest.fixture
def supplier(client, demo):
    """Highland Coffee Growers, a supplier of Ember Roasters."""
    priya = as_person(demo, "priya", "ember")
    body = {"name": "Highland Coffee Growers", "is_supplier": True, "currency": "USD"}
    response = client.post(f"/companies/{demo['alias_ember']}/partners", json=body, headers=priya)
    assert response.status_code == 201, response.text
    return response.json()


def draft(supplier, *lines):
    return {"partner_id": supplier["id"], "expected_date": "2026-12-15", "notes": "Deliver to the roastery",
            "lines": [{"description": d, "quantity": q, "unit": "kg", "unit_price": p} for d, q, p in lines]}


SMALL = [("Ethiopia Yirgacheffe green beans", "20", "9.50")]            # 190.00
LARGE = [("Colombia Huila green beans", "100", "8.25"),                 # 825.00
         ("Brazil Santos green beans", "60", "6.40")]                   # 384.00 -> 1209.00


def test_buyer_creates_a_draft_with_number_and_total(client, demo, leo, supplier):
    created = client.post(url(demo), json=draft(supplier, *LARGE), headers=as_person(demo, "leo", "ember"))
    assert created.status_code == 201, created.text
    po = created.json()
    assert po["number"].startswith("PO-") and po["number"].endswith("-0001")
    assert po["status"] == "draft" and po["supplier_name"] == "Highland Coffee Growers"
    assert po["total"] == "1209.00"
    assert [(line["line_no"], line["amount"]) for line in po["lines"]] == [(1, "825.00"), (2, "384.00")]
    assert po["approval_limit"] == "1000"


def test_editing_a_draft_replaces_the_lines(client, demo, leo, supplier):
    leo_h = as_person(demo, "leo", "ember")
    po = client.post(url(demo), json=draft(supplier, *LARGE), headers=leo_h).json()
    edited = client.put(url(demo, f"/{po['id']}"), json=draft(supplier, *SMALL), headers=leo_h)
    assert edited.status_code == 200, edited.text
    assert edited.json()["total"] == "190.00" and len(edited.json()["lines"]) == 1


def test_small_order_is_approved_on_submit(client, demo, leo, supplier):
    leo_h = as_person(demo, "leo", "ember")
    po = client.post(url(demo), json=draft(supplier, *SMALL), headers=leo_h).json()
    submitted = client.post(url(demo, f"/{po['id']}/submit"), headers=leo_h).json()
    assert submitted["status"] == "approved" and submitted["approved_by"] == str(leo)


def test_large_order_from_a_buyer_waits_for_owner_approval(client, demo, leo, supplier):
    leo_h, priya = as_person(demo, "leo", "ember"), as_person(demo, "priya", "ember")
    po = client.post(url(demo), json=draft(supplier, *LARGE), headers=leo_h).json()

    assert client.post(url(demo, f"/{po['id']}/submit"), headers=leo_h).json()["status"] == "pending_approval"
    assert client.post(url(demo, f"/{po['id']}/approve"), headers=leo_h).status_code == 403   # not his own
    approved = client.post(url(demo, f"/{po['id']}/approve"), headers=priya).json()
    assert approved["status"] == "approved" and approved["approved_by"] == str(demo["priya"])

    sent = client.post(url(demo, f"/{po['id']}/send"), headers=leo_h).json()
    assert sent["status"] == "sent" and sent["sent_at"] is not None


def test_owner_never_needs_approval(client, demo, supplier):
    priya = as_person(demo, "priya", "ember")
    po = client.post(url(demo), json=draft(supplier, *LARGE), headers=priya).json()
    assert client.post(url(demo, f"/{po['id']}/submit"), headers=priya).json()["status"] == "approved"


def test_company_can_change_the_approval_limit(client, connection, demo, leo, supplier):
    set_tenant_context(connection, company_id=demo["ember"])
    connection.execute(text("INSERT INTO companies.role_settings (company_id, role, setting, value) "
                            "VALUES (:c, 'buyer', 'po_approval_limit', '{\"amount\": 5000}')"), {"c": demo["ember"]})
    leo_h = as_person(demo, "leo", "ember")
    po = client.post(url(demo), json=draft(supplier, *LARGE), headers=leo_h).json()
    assert po["approval_limit"] == "5000"
    assert client.post(url(demo, f"/{po['id']}/submit"), headers=leo_h).json()["status"] == "approved"


def test_rejected_order_goes_back_to_draft(client, demo, leo, supplier):
    leo_h, priya = as_person(demo, "leo", "ember"), as_person(demo, "priya", "ember")
    po = client.post(url(demo), json=draft(supplier, *LARGE), headers=leo_h).json()
    client.post(url(demo, f"/{po['id']}/submit"), headers=leo_h)
    assert client.post(url(demo, f"/{po['id']}/reject"), headers=priya).json()["status"] == "draft"


def test_steps_must_happen_in_order(client, demo, leo, supplier):
    leo_h = as_person(demo, "leo", "ember")
    empty = client.post(url(demo), json=draft(supplier), headers=leo_h).json()
    assert client.post(url(demo, f"/{empty['id']}/submit"), headers=leo_h).status_code == 422   # no lines
    assert client.post(url(demo, f"/{empty['id']}/send"), headers=leo_h).status_code == 409     # not approved

    po = client.post(url(demo), json=draft(supplier, *SMALL), headers=leo_h).json()
    client.post(url(demo, f"/{po['id']}/submit"), headers=leo_h)
    edit = client.put(url(demo, f"/{po['id']}"), json=draft(supplier, *LARGE), headers=leo_h)
    assert edit.status_code == 409 and "approved" in edit.json()["detail"]                   # only drafts change


def test_cancel(client, demo, leo, supplier):
    leo_h = as_person(demo, "leo", "ember")
    po = client.post(url(demo), json=draft(supplier, *SMALL), headers=leo_h).json()
    cancelled = client.post(url(demo, f"/{po['id']}/cancel"), headers=leo_h).json()
    assert cancelled["status"] == "cancelled" and cancelled["cancelled_at"] is not None
    assert client.post(url(demo, f"/{po['id']}/cancel"), headers=leo_h).status_code == 409


def test_only_suppliers_can_be_ordered_from(client, demo, leo):
    priya = as_person(demo, "priya", "ember")
    cafe = client.post(f"/companies/{demo['alias_ember']}/partners",
                       json={"name": "Blue Door Cafe", "is_customer": True}, headers=priya).json()
    response = client.post(url(demo), json=draft(cafe, *SMALL), headers=as_person(demo, "leo", "ember"))
    assert response.status_code == 422 and "not one of your suppliers" in response.json()["detail"]


def test_roles_without_purchasing_can_only_view(client, demo, leo, supplier):
    dana = as_person(demo, "dana", "ember", "corner")   # AR at Ember
    po = client.post(url(demo), json=draft(supplier, *SMALL), headers=as_person(demo, "leo", "ember")).json()
    assert client.get(url(demo), headers=dana).status_code == 200
    assert client.post(url(demo), json=draft(supplier, *SMALL), headers=dana).status_code == 403
    assert client.post(url(demo, f"/{po['id']}/submit"), headers=dana).status_code == 403


def test_list_filters_and_search(client, demo, leo, supplier):
    leo_h = as_person(demo, "leo", "ember")
    first = client.post(url(demo), json=draft(supplier, *SMALL), headers=leo_h).json()
    client.post(url(demo), json=draft(supplier, *LARGE), headers=leo_h)
    client.post(url(demo, f"/{first['id']}/submit"), headers=leo_h)

    everything = client.get(url(demo), headers=leo_h).json()
    assert len(everything) == 2 and everything[0]["created_at"] >= everything[1]["created_at"]
    approved = client.get(url(demo), params={"status": "approved"}, headers=leo_h).json()
    assert [po["number"] for po in approved] == [first["number"]]
    assert len(client.get(url(demo), params={"q": "highland"}, headers=leo_h).json()) == 2
    assert client.get(url(demo), params={"status": "nonsense"}, headers=leo_h).status_code == 422


def test_another_companys_orders_are_invisible(client, demo, leo, supplier):
    po = client.post(url(demo), json=draft(supplier, *SMALL), headers=as_person(demo, "leo", "ember")).json()
    maya = as_person(demo, "maya", "corner")
    assert client.get(url(demo, company="corner"), headers=maya).json() == []
    assert client.get(url(demo, f"/{po['id']}", company="corner"), headers=maya).status_code == 404
