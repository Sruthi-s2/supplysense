"""Partner endpoints through the real app, with test tokens and the real database (rolled back)."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.shared.auth import get_token_verifier
from app.shared.db import get_connection
from tests.tokens import bearer, make_token, verifier_for_tests

pytestmark = pytest.mark.db


@pytest.fixture
def client(connection):
    app.dependency_overrides[get_token_verifier] = verifier_for_tests
    app.dependency_overrides[get_connection] = lambda: connection
    yield TestClient(app)
    app.dependency_overrides.clear()


def as_person(demo, person, *companies):
    token = make_token(demo[person], organizations=[demo[f"alias_{c}"] for c in companies],
                       email=f"{person}-{uuid.uuid4().hex[:6]}@test.example", preferred_username=person)
    return bearer(token)


def url(demo, company, rest=""):
    return f"/companies/{demo[f'alias_{company}']}/partners{rest}"


HIGHLAND = {"name": "Highland Coffee Growers", "is_supplier": True, "payment_terms_days": 45,
            "contact_email": "orders@highland.example"}
CAFE = {"name": "Blue Door Cafe", "is_customer": True, "credit_limit": "2500.00"}


def test_owner_adds_and_lists_partners(client, demo):
    priya = as_person(demo, "priya", "ember")
    created = client.post(url(demo, "ember"), json=HIGHLAND, headers=priya)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["connection_status"] == "offline" and body["currency"] == "USD" and body["status"] == "active"

    client.post(url(demo, "ember"), json=CAFE, headers=priya)
    names = [p["name"] for p in client.get(url(demo, "ember"), headers=priya).json()]
    assert names == ["Blue Door Cafe", "Highland Coffee Growers"]  # sorted by name


def test_filter_and_search(client, demo):
    priya = as_person(demo, "priya", "ember")
    client.post(url(demo, "ember"), json=HIGHLAND, headers=priya)
    client.post(url(demo, "ember"), json=CAFE, headers=priya)

    suppliers = client.get(url(demo, "ember"), params={"kind": "supplier"}, headers=priya).json()
    assert [p["name"] for p in suppliers] == ["Highland Coffee Growers"]
    found = client.get(url(demo, "ember"), params={"q": "highland.example"}, headers=priya).json()
    assert [p["name"] for p in found] == ["Highland Coffee Growers"]


def test_every_role_can_view_but_only_owner_or_admin_can_change(client, demo):
    priya, dana = as_person(demo, "priya", "ember"), as_person(demo, "dana", "ember", "corner")
    partner = client.post(url(demo, "ember"), json=HIGHLAND, headers=priya).json()

    assert client.get(url(demo, "ember"), headers=dana).status_code == 200          # Dana is AR at Ember
    assert client.post(url(demo, "ember"), json=CAFE, headers=dana).status_code == 403
    patch = client.patch(url(demo, "ember", f"/{partner['id']}"), json={"payment_terms_days": 60}, headers=dana)
    assert patch.status_code == 403


def test_another_companys_partner_is_invisible(client, demo):
    priya, maya = as_person(demo, "priya", "ember"), as_person(demo, "maya", "corner")
    partner = client.post(url(demo, "ember"), json=HIGHLAND, headers=priya).json()

    assert client.get(url(demo, "corner"), headers=maya).json() == []
    # Even with the id, through Corner Cup's address: not found, so nothing leaks about whether it exists.
    assert client.get(url(demo, "corner", f"/{partner['id']}"), headers=maya).status_code == 404


def test_update_and_archive(client, demo):
    priya = as_person(demo, "priya", "ember")
    partner = client.post(url(demo, "ember"), json=CAFE, headers=priya).json()

    updated = client.patch(url(demo, "ember", f"/{partner['id']}"),
                           json={"is_supplier": True, "credit_limit": "4000"}, headers=priya).json()
    assert updated["is_customer"] and updated["is_supplier"] and updated["credit_limit"] == "4000.00"

    client.patch(url(demo, "ember", f"/{partner['id']}"), json={"status": "archived"}, headers=priya)
    assert client.get(url(demo, "ember"), headers=priya).json() == []
    archived = client.get(url(demo, "ember"), params={"include_archived": "true"}, headers=priya).json()
    assert [p["status"] for p in archived] == ["archived"]


def test_clear_answers_for_bad_input(client, demo):
    priya = as_person(demo, "priya", "ember")
    assert client.post(url(demo, "ember"), json={"name": "Nobody"}, headers=priya).status_code == 422
    assert client.post(url(demo, "ember"), json={**CAFE, "currency": "usd"}, headers=priya).status_code == 422
    assert client.post(url(demo, "ember"), json={**CAFE, "payment_terms_days": 400}, headers=priya).status_code == 422

    client.post(url(demo, "ember"), json=CAFE, headers=priya)
    duplicate = client.post(url(demo, "ember"), json=CAFE, headers=priya)
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "A partner with this name already exists"

    partner = client.get(url(demo, "ember"), headers=priya).json()[0]
    neither = client.patch(url(demo, "ember", f"/{partner['id']}"), json={"is_customer": False}, headers=priya)
    assert neither.status_code == 422
