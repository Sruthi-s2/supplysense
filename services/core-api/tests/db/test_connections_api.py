"""Connecting two SupplySense companies through the API: send, accept, decline, cancel.

Demo data: Ember (Priya owner), Corner Cup (Maya and Dana AP). Each test makes Maya admin at Corner Cup
so someone there can answer. Everything is rolled back after each test.
"""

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
def client(connection, demo):
    set_tenant_context(connection, company_id=demo["corner"])
    connection.execute(text("INSERT INTO companies.memberships (company_id, user_id, role) VALUES (:c, :u, 'admin')"),
                       {"c": demo["corner"], "u": demo["maya"]})
    app.dependency_overrides[get_token_verifier] = verifier_for_tests
    app.dependency_overrides[get_connection] = lambda: connection
    yield TestClient(app)
    app.dependency_overrides.clear()


def as_person(demo, person, *companies):
    return bearer(make_token(demo[person], organizations=[demo[f"alias_{c}"] for c in companies],
                             email=f"{person}-{uuid.uuid4().hex[:6]}@test.example", preferred_username=person))


def base(demo, company):
    return f"/companies/{demo[f'alias_{company}']}"


def invite(client, demo, **extra):
    body = {"to_alias": demo["alias_corner"], "as_customer": True, "as_supplier": True, **extra}
    return client.post(f"{base(demo, 'ember')}/connections", json=body, headers=as_person(demo, "priya", "ember"))


def partners_of(client, demo, company, person):
    response = client.get(f"{base(demo, company)}/partners", headers=as_person(demo, person, company))
    return {p["name"]: p for p in response.json()}


def test_look_up_a_company_by_supplysense_id(client, demo):
    priya = as_person(demo, "priya", "ember")
    found = client.get(f"{base(demo, 'ember')}/directory/{demo['alias_corner']}", headers=priya)
    assert found.json() == {"alias": demo["alias_corner"], "name": "Corner Cup Cafes (test)"}
    assert client.get(f"{base(demo, 'ember')}/directory/no-such-company", headers=priya).status_code == 404


def test_full_connection_both_sides_see_the_mirror_image(client, demo):
    sent = invite(client, demo)
    assert sent.status_code == 201, sent.text
    assert sent.json()["direction"] == "outgoing" and sent.json()["status"] == "pending"
    assert partners_of(client, demo, "ember", "priya")["Corner Cup Cafes (test)"]["connection_status"] == "invited"

    maya = as_person(demo, "maya", "corner")
    incoming = client.get(f"{base(demo, 'corner')}/connections", headers=maya).json()
    assert [c["direction"] for c in incoming] == ["incoming"]
    assert incoming[0]["other_company"]["name"] == "Ember Roasters (test)"

    accepted = client.post(f"{base(demo, 'corner')}/connections/{incoming[0]['id']}/accept", headers=maya)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"

    ember_side = partners_of(client, demo, "ember", "priya")["Corner Cup Cafes (test)"]
    corner_side = partners_of(client, demo, "corner", "maya")["Ember Roasters (test)"]
    assert ember_side["connection_status"] == corner_side["connection_status"] == "connected"
    # Ember sells to and buys from Corner Cup; Corner Cup buys from and sells to Ember.
    assert corner_side["is_customer"] and corner_side["is_supplier"]


def test_one_way_relationship_is_mirrored(client, demo):
    request = invite(client, demo, as_supplier=False).json()  # Ember sees Corner Cup only as a customer
    client.post(f"{base(demo, 'corner')}/connections/{request['id']}/accept", headers=as_person(demo, "maya", "corner"))
    corner_side = partners_of(client, demo, "corner", "maya")["Ember Roasters (test)"]
    assert corner_side["is_supplier"] and not corner_side["is_customer"]  # so Ember is Corner Cup's supplier


def test_decline_puts_the_sender_back_to_offline(client, demo):
    request = invite(client, demo).json()
    declined = client.post(f"{base(demo, 'corner')}/connections/{request['id']}/decline",
                           headers=as_person(demo, "maya", "corner"))
    assert declined.json()["status"] == "declined"
    assert partners_of(client, demo, "ember", "priya")["Corner Cup Cafes (test)"]["connection_status"] == "offline"
    assert partners_of(client, demo, "corner", "maya") == {}  # nothing created on Corner Cup's side


def test_sender_can_cancel_and_send_again(client, demo):
    request = invite(client, demo).json()
    priya = as_person(demo, "priya", "ember")
    cancelled = client.post(f"{base(demo, 'ember')}/connections/{request['id']}/cancel", headers=priya)
    assert cancelled.json()["status"] == "cancelled"
    assert invite(client, demo).status_code == 201  # the same partner record is reused


def test_link_an_existing_offline_partner(client, demo):
    priya = as_person(demo, "priya", "ember")
    offline = client.post(f"{base(demo, 'ember')}/partners", json={"name": "Corner Cup", "is_customer": True},
                          headers=priya).json()
    sent = invite(client, demo, partner_id=offline["id"])
    assert sent.status_code == 201, sent.text
    names = partners_of(client, demo, "ember", "priya")
    assert list(names) == ["Corner Cup"] and names["Corner Cup"]["connection_status"] == "invited"


def test_mistakes_get_clear_answers(client, demo):
    priya = as_person(demo, "priya", "ember")
    to_self = client.post(f"{base(demo, 'ember')}/connections",
                          json={"to_alias": demo["alias_ember"], "as_customer": True}, headers=priya)
    assert to_self.status_code == 422

    request = invite(client, demo).json()
    assert invite(client, demo).status_code == 409  # already waiting

    reverse = client.post(f"{base(demo, 'corner')}/connections",
                          json={"to_alias": demo["alias_ember"], "as_supplier": True},
                          headers=as_person(demo, "maya", "corner"))
    assert reverse.status_code == 409 and "Accept it instead" in reverse.json()["detail"]

    # The sender cannot accept its own request; only owner or admin can answer.
    assert client.post(f"{base(demo, 'ember')}/connections/{request['id']}/accept", headers=priya).status_code == 404
    dana = as_person(demo, "dana", "ember", "corner")  # AP at Corner Cup
    assert client.post(f"{base(demo, 'corner')}/connections/{request['id']}/accept", headers=dana).status_code == 403

    maya = as_person(demo, "maya", "corner")
    client.post(f"{base(demo, 'corner')}/connections/{request['id']}/accept", headers=maya)
    again = client.post(f"{base(demo, 'corner')}/connections/{request['id']}/accept", headers=maya)
    assert again.status_code == 409
    assert invite(client, demo).status_code == 409  # already connected


def test_a_third_company_sees_nothing(client, demo, connection):
    request = invite(client, demo).json()
    third = uuid.uuid4()
    set_tenant_context(connection, company_id=third)
    connection.execute(text("INSERT INTO companies.companies (id, keycloak_org_id, alias, name) VALUES (:i, :k, :a, 'Third')"),
                       {"i": third, "k": f"kc-{third}", "a": f"test-third-{third.hex[:8]}"})
    connection.execute(text("INSERT INTO companies.memberships (company_id, user_id, role) VALUES (:c, :u, 'owner')"),
                       {"c": third, "u": demo["priya"]})
    headers = bearer(make_token(demo["priya"], organizations=[f"test-third-{third.hex[:8]}"],
                                email=f"p-{third.hex[:6]}@test.example"))
    base_third = f"/companies/test-third-{third.hex[:8]}"
    assert client.get(f"{base_third}/connections", headers=headers).json() == []
    assert client.post(f"{base_third}/connections/{request['id']}/accept", headers=headers).status_code == 404


def test_accepting_links_an_offline_partner_with_the_same_name(client, demo):
    maya = as_person(demo, "maya", "corner")
    client.post(f"{base(demo, 'corner')}/partners", json={"name": "Ember Roasters (test)", "is_supplier": True},
                headers=maya)
    request = invite(client, demo).json()
    accepted = client.post(f"{base(demo, 'corner')}/connections/{request['id']}/accept", headers=maya)
    assert accepted.status_code == 200, accepted.text
    corner = partners_of(client, demo, "corner", "maya")
    assert list(corner) == ["Ember Roasters (test)"]
    assert corner["Ember Roasters (test)"]["connection_status"] == "connected"


# Emails ----------------------------------------------------------------------

@pytest.fixture
def outbox(monkeypatch):
    """Captures connection emails instead of sending them."""
    sent: list[dict] = []

    def fake_send(**message):
        sent.append(message)
        return True

    monkeypatch.setattr("app.modules.partners.notify.send_email", fake_send)
    return sent


def email_of(demo, person):
    return f"{person}-{demo[person]}@test.example"


def test_a_request_emails_only_the_receivers_owners_and_admins(client, demo, outbox):
    assert invite(client, demo, message="Let's trade").status_code == 201
    # Corner Cup: Maya is admin (and AP), Dana is AP only, so only Maya hears about it.
    assert [m["to"] for m in outbox] == [email_of(demo, "maya")]
    assert outbox[0]["subject"] == "Ember Roasters (test) wants to connect on SupplySense"
    assert "Let's trade" in outbox[0]["body"] and "http" not in outbox[0]["body"]


def test_accepting_and_declining_email_the_senders_owners_and_admins(client, demo, outbox):
    maya = as_person(demo, "maya", "corner")
    request_id = invite(client, demo).json()["id"]
    outbox.clear()
    assert client.post(f"{base(demo, 'corner')}/connections/{request_id}/accept", headers=maya).status_code == 200
    # Ember: Priya is owner, Dana is AR only.
    assert [(m["to"], m["subject"]) for m in outbox] == [
        (email_of(demo, "priya"), "Corner Cup Cafes (test) accepted your connection request")]


def test_declining_emails_the_sender(client, demo, outbox):
    maya = as_person(demo, "maya", "corner")
    request_id = invite(client, demo).json()["id"]
    outbox.clear()
    assert client.post(f"{base(demo, 'corner')}/connections/{request_id}/decline", headers=maya).status_code == 200
    assert [(m["to"], m["subject"]) for m in outbox] == [
        (email_of(demo, "priya"), "Corner Cup Cafes (test) declined your connection request")]


def test_withdrawing_sends_no_email(client, demo, outbox):
    request_id = invite(client, demo).json()["id"]
    outbox.clear()
    cancelled = client.post(f"{base(demo, 'ember')}/connections/{request_id}/cancel",
                            headers=as_person(demo, "priya", "ember"))
    assert cancelled.status_code == 200 and outbox == []
