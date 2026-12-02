"""No self sign-up: the website asks for a demo, a platform admin onboards the company and invites its first owner."""

import uuid

import pytest

from app.main import app
from app.shared.keycloak_admin import InviteFailed, get_keycloak_admin
from tests.db.test_payables_api import as_person, client, ok, setup  # noqa: F401  (fixtures)
from tests.tokens import bearer, make_token

pytestmark = pytest.mark.db

FORM = {"name": "Ana Silva", "email": "Ana@Harbour-Foods.example", "company_name": "Harbour Foods",
        "job_title": "Finance lead", "team_size": "11-50", "message": "We buy from 40 suppliers."}


class FakeKeycloak:
    def __init__(self):
        self.organizations, self.invited, self.users, self.fail = {}, [], {}, False

    def create_organization(self, alias, name):
        if self.fail:
            raise InviteFailed("Keycloak not reachable")
        return self.organizations.setdefault(alias, f"org-{uuid.uuid4()}")

    def invite(self, organization_id, email, first_name, last_name):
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


@pytest.fixture
def mails(monkeypatch):
    sent = []
    monkeypatch.setattr("app.modules.companies.services.send_email",
                        lambda **message: sent.append(message) or True)
    return sent


def sam():
    return bearer(make_token(uuid.uuid4(), organizations=[], realm_access={"roles": ["platform-admin"]},
                             email="sam@supplysense.example", preferred_username="sam"))


def onboarding(alias, **extra):
    return {"name": "Harbour Foods", "alias": alias, "owner_name": "Ana Silva",
            "owner_email": "ana@harbour-foods.example", **extra}


def test_anyone_can_request_a_demo_and_the_platform_team_is_told(client, mails):
    assert ok(client.post("/public/demo-requests", json=FORM), 201) == {"received": True}
    assert [m["to"] for m in mails] == ["platform-team@supplysense.local", "ana@harbour-foods.example"]
    assert "Harbour Foods" in mails[0]["subject"] and "40 suppliers" in mails[0]["body"]

    mine = [r for r in ok(client.get("/platform/demo-requests", headers=sam())) if r["email"] == "ana@harbour-foods.example"]
    assert [(r["company_name"], r["team_size"], r["status"]) for r in mine] == [("Harbour Foods", "11-50", "new")]


def test_bots_filling_the_hidden_field_are_thanked_and_ignored(client, mails):
    before = len(ok(client.get("/platform/demo-requests", headers=sam())))
    assert ok(client.post("/public/demo-requests", json={**FORM, "website": "http://spam.example"}), 201)["received"]
    assert mails == [] and len(ok(client.get("/platform/demo-requests", headers=sam()))) == before


def test_only_platform_admins_see_demo_requests(client, setup, mails):
    ok(client.post("/public/demo-requests", json=FORM), 201)
    priya = as_person(setup, "priya", "ember")  # a company owner, not the platform
    assert client.get("/platform/demo-requests", headers=priya).status_code == 403
    assert client.get("/platform/demo-requests").status_code == 401
    assert client.post("/platform/companies", json=onboarding("harbour-x"), headers=priya).status_code == 403


def test_the_form_is_checked(client, mails):
    assert client.post("/public/demo-requests", json={**FORM, "email": "not-an-email"}).status_code == 422
    assert client.post("/public/demo-requests", json={**FORM, "team_size": "huge"}).status_code == 422
    assert client.post("/public/demo-requests", json={**FORM, "company_name": ""}).status_code == 422


def test_platform_admin_tracks_a_request(client, mails):
    ok(client.post("/public/demo-requests", json=FORM), 201)
    request = next(r for r in ok(client.get("/platform/demo-requests", headers=sam())) if r["company_name"] == "Harbour Foods")
    updated = ok(client.put(f"/platform/demo-requests/{request['id']}/status", json={"status": "contacted"}, headers=sam()))
    assert next(r for r in updated if r["id"] == request["id"])["status"] == "contacted"
    assert client.put(f"/platform/demo-requests/{uuid.uuid4()}/status", json={"status": "declined"},
                      headers=sam()).status_code == 404
    assert client.put(f"/platform/demo-requests/{request['id']}/status", json={"status": "onboarded"},
                      headers=sam()).status_code == 422  # only onboarding itself sets "onboarded"


def test_onboarding_creates_the_company_and_invites_its_owner(client, keycloak, mails):
    ok(client.post("/public/demo-requests", json=FORM), 201)
    request = next(r for r in ok(client.get("/platform/demo-requests", headers=sam())) if r["company_name"] == "Harbour Foods")
    alias = f"harbour-{uuid.uuid4().hex[:6]}"

    body = ok(client.post("/platform/companies", json=onboarding(alias, demo_request_id=request["id"]), headers=sam()), 201)
    assert body["email_sent"] is True
    assert (body["company"]["alias"], body["company"]["status"], body["company"]["members"]) == (alias, "active", 1)
    organization = keycloak.organizations[alias]
    assert keycloak.invited == [(organization, "ana@harbour-foods.example", "Ana", "Silva")]

    request = next(r for r in ok(client.get("/platform/demo-requests", headers=sam())) if r["id"] == request["id"])
    assert (request["status"], request["company_alias"]) == ("onboarded", alias)

    # The owner signs in (Keycloak now puts the company's organization into her token) and can run her company.
    ana = bearer(make_token(uuid.UUID(keycloak.users["ana@harbour-foods.example"]), organizations=[alias],
                            email="ana@harbour-foods.example", preferred_username="ana@harbour-foods.example"))
    me = ok(client.get("/me", headers=ana))
    assert [(c["alias"], c["roles"]) for c in me["companies"]] == [(alias, ["owner"])]
    team = ok(client.get(f"/companies/{alias}/team", headers=ana))
    assert team["can_manage"] is True and [m["roles"] for m in team["members"]] == [["owner"]]

    # Other companies can find it in the directory to connect with it.
    assert alias in [c["alias"] for c in ok(client.get("/platform/companies", headers=sam()))]


def test_onboarding_refuses_a_taken_id_and_keeps_nothing_when_keycloak_fails(client, setup, keycloak, mails):
    taken = setup["alias_ember"]
    assert client.post("/platform/companies", json=onboarding(taken), headers=sam()).status_code == 409
    assert client.post("/platform/companies", json=onboarding("Not Valid!"), headers=sam()).status_code == 422

    keycloak.fail = True
    alias = f"harbour-{uuid.uuid4().hex[:6]}"
    response = client.post("/platform/companies", json=onboarding(alias), headers=sam())
    assert response.status_code == 502 and "Keycloak" in response.json()["detail"]
    assert alias not in [c["alias"] for c in ok(client.get("/platform/companies", headers=sam()))]


def test_onboarding_needs_the_keycloak_service_account(client, mails):
    app.dependency_overrides[get_keycloak_admin] = lambda: None
    try:
        assert client.post("/platform/companies", json=onboarding("harbour-y"), headers=sam()).status_code == 503
    finally:
        app.dependency_overrides.pop(get_keycloak_admin, None)

