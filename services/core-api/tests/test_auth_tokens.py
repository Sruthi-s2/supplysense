"""Check 1 (the token) and check 2 (company in the token). No database or Keycloak needed."""

import time

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.shared.auth import CompanyContext, Principal, company_context, current_principal, get_token_verifier
from app.shared.db import get_connection
from tests.tokens import OTHER_KEY, bearer, make_token, verifier_for_tests

app = FastAPI()


@app.get("/whoami")
def whoami(principal: Principal = Depends(current_principal)):
    return {"username": principal.username, "organizations": sorted(principal.organizations),
            "platform_admin": principal.is_platform_admin}


@app.get("/companies/{company_alias}/ping")
def ping(company: CompanyContext = Depends(company_context)):
    return {"company": company.alias}


def _no_database():
    yield None  # check 2 must refuse before the database is ever used


app.dependency_overrides[get_token_verifier] = verifier_for_tests
app.dependency_overrides[get_connection] = _no_database
client = TestClient(app)


def test_valid_token_is_accepted():
    response = client.get("/whoami", headers=bearer(make_token(organizations=["ember-roasters"])))
    assert response.status_code == 200
    assert response.json() == {"username": "priya", "organizations": ["ember-roasters"], "platform_admin": False}


def test_platform_admin_role_is_recognised():
    token = make_token(realm_access={"roles": ["platform-admin", "default-roles-supplysense"]})
    assert client.get("/whoami", headers=bearer(token)).json()["platform_admin"] is True


@pytest.mark.parametrize(
    "token, reason",
    [
        (make_token(exp=int(time.time()) - 60), "expired"),
        (make_token(key=OTHER_KEY), "signed with a different key"),
        (make_token(iss="http://evil.example/realms/supplysense"), "issued by another server"),
        (make_token(azp="some-other-app"), "issued to an app we do not accept"),
        ("not-a-token", "not a token at all"),
    ],
)
def test_bad_tokens_are_refused_with_401(token, reason):
    response = client.get("/whoami", headers=bearer(token))
    assert response.status_code == 401, reason
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_missing_token_is_refused_with_401():
    assert client.get("/whoami").status_code == 401


def test_company_not_in_token_is_refused_with_403():
    token = make_token(organizations=["ember-roasters"])
    response = client.get("/companies/corner-cup/ping", headers=bearer(token))
    assert response.status_code == 403
    assert response.json()["detail"] == "You are not a member of this company"
