"""The /me endpoints through the real app, with test tokens and the real database (rolled back)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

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


def token_for(demo, person, *companies, **claims):
    claims.setdefault("email", f"{person}-{uuid.uuid4().hex[:6]}@test.example")
    claims.setdefault("preferred_username", person)
    return make_token(demo[person], organizations=[demo[f"alias_{c}"] for c in companies], **claims)


def test_dana_sees_both_companies_with_her_role_in_each(client, demo):
    response = client.get("/me", headers=bearer(token_for(demo, "dana", "ember", "corner")))
    assert response.status_code == 200
    body = response.json()
    roles = {company["alias"]: company["roles"] for company in body["companies"]}
    assert roles == {demo["alias_ember"]: ["ar"], demo["alias_corner"]: ["ap"]}
    assert body["user"]["username"] == "dana"
    assert body["platform_admin"] is False


def test_priya_sees_only_ember(client, demo):
    body = client.get("/me", headers=bearer(token_for(demo, "priya", "ember"))).json()
    assert [company["alias"] for company in body["companies"]] == [demo["alias_ember"]]


def test_company_listed_only_when_keycloak_and_database_agree(client, demo):
    """Dana's token lists only Ember (say Keycloak removed her from Corner Cup): Corner Cup is not shown."""
    body = client.get("/me", headers=bearer(token_for(demo, "dana", "ember"))).json()
    assert [company["alias"] for company in body["companies"]] == [demo["alias_ember"]]


def test_first_sign_in_creates_the_person(client, connection):
    newcomer = uuid.uuid4()
    token = make_token(newcomer, email=f"new-{newcomer.hex[:6]}@test.example", name="New Person",
                       preferred_username="newcomer")
    body = client.get("/me", headers=bearer(token)).json()
    assert body["companies"] == []
    name = connection.execute(text("SELECT display_name FROM companies.users WHERE id = :id"), {"id": newcomer})
    assert name.scalar_one() == "New Person"


def test_platform_admin_flag(client, demo):
    token = token_for(demo, "maya", "corner", realm_access={"roles": ["platform-admin"]})
    assert client.get("/me", headers=bearer(token)).json()["platform_admin"] is True


def test_my_roles_in_company(client, demo):
    response = client.get(f"/companies/{demo['alias_corner']}/me", headers=bearer(token_for(demo, "dana", "ember", "corner")))
    assert response.status_code == 200
    assert response.json()["company"]["roles"] == ["ap"]


def test_my_roles_in_a_company_i_do_not_belong_to(client, demo):
    response = client.get(f"/companies/{demo['alias_corner']}/me", headers=bearer(token_for(demo, "priya", "ember")))
    assert response.status_code == 403


def test_me_without_token(client):
    assert client.get("/me").status_code == 401
