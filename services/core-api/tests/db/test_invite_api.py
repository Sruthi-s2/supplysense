"""Inviting a brand-new employee: Keycloak sign-in, company organization, roles here."""

import uuid

import pytest

from app.main import app
from app.shared.keycloak_admin import InviteFailed, get_keycloak_admin
from tests.db.test_payables_api import as_person, base, client, ok, setup  # noqa: F401  (fixtures)

pytestmark = pytest.mark.db


class FakeKeycloak:
    def __init__(self):
        self.invited, self.users, self.fail = [], {}, False

    def invite(self, organization_id, email, first_name, last_name):
        if self.fail:
            raise InviteFailed("Keycloak not reachable")
        self.invited.append((organization_id, email, first_name, last_name))
        new = email not in self.users
        self.users.setdefault(email, str(uuid.uuid4()))
        return self.users[email], new


@pytest.fixture
def keycloak():
    fake = FakeKeycloak()
    app.dependency_overrides[get_keycloak_admin] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_keycloak_admin, None)


def test_owner_invites_a_new_person(client, setup, keycloak):
    priya = as_person(setup, "priya", "ember")
    url = f"{base(setup, 'ember')}/team/invite"
    body = ok(client.post(url, json={"name": "Sam Lee", "email": "Sam.Lee@Example.com", "roles": ["ap", "buyer"]},
                          headers=priya), 201)
    assert body["email_sent"] is True
    assert [i[1:] for i in keycloak.invited] == [("sam.lee@example.com", "Sam", "Lee")]
    assert keycloak.invited[0][0]  # the company's stored Keycloak organization id
    sam = next(m for m in body["team"]["members"] if m["email"] == "sam.lee@example.com")
    assert (sam["name"], sam["roles"]) == ("Sam Lee", ["ap", "buyer"])

    again = ok(client.post(url, json={"name": "Sam Lee", "email": "sam.lee@example.com", "roles": ["viewer"]},
                           headers=priya), 201)
    assert again["email_sent"] is False  # already has a sign-in: roles are added, no second email
    assert next(m for m in again["team"]["members"] if m["name"] == "Sam Lee")["roles"] == ["ap", "buyer", "viewer"]


def test_who_may_invite(client, setup, keycloak):
    dana = as_person(setup, "dana", "ember")
    body = {"name": "X Y", "email": "x@y.example", "roles": ["ap"]}
    assert client.post(f"{base(setup, 'ember')}/team/invite", json=body, headers=dana).status_code == 403
    priya_corner = as_person(setup, "priya", "corner")  # admin at Corner Cup, not owner
    owner = {**body, "roles": ["owner"]}
    assert client.post(f"{base(setup, 'corner')}/team/invite", json=owner, headers=priya_corner).status_code == 403
    assert client.post(f"{base(setup, 'ember')}/team/invite", json={**body, "email": "not-an-email"},
                       headers=as_person(setup, "priya", "ember")).status_code == 422
    assert keycloak.invited == []


def test_keycloak_problems_are_explained(client, setup, keycloak):
    priya = as_person(setup, "priya", "ember")
    keycloak.fail = True
    response = client.post(f"{base(setup, 'ember')}/team/invite", json={"name": "A B", "email": "a@b.example",
                                                                        "roles": ["ap"]}, headers=priya)
    assert response.status_code == 502 and "Keycloak not reachable" in response.json()["detail"]
    app.dependency_overrides[get_keycloak_admin] = lambda: None
    off = client.post(f"{base(setup, 'ember')}/team/invite", json={"name": "A B", "email": "a@b.example",
                                                                   "roles": ["ap"]}, headers=priya)
    assert off.status_code == 503 and "not set up" in off.json()["detail"]
