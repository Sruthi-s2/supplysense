"""Checks 3 and 4: membership in our database, and the row-level security context (real database)."""

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.shared.auth import CompanyContext, company_context, get_token_verifier
from app.shared.db import get_connection
from app.shared.tenancy import set_tenant_context
from tests.tokens import bearer, make_token, verifier_for_tests

pytestmark = pytest.mark.db


@pytest.fixture
def client(connection):
    app = FastAPI()

    @app.get("/companies/{company_alias}/whoami")
    def whoami(company: CompanyContext = Depends(company_context)):
        visible = company.connection.execute(text("SELECT count(DISTINCT company_id) FROM companies.memberships"))
        return {
            "company_id": str(company.company_id),
            "name": company.name,
            "roles": sorted(company.roles),
            "context": str(company.connection.execute(text("SELECT tenancy.current_company_id()")).scalar_one()),
            "companies_visible_in_memberships": visible.scalar_one(),
        }

    app.dependency_overrides[get_token_verifier] = verifier_for_tests
    app.dependency_overrides[get_connection] = lambda: connection  # the test's rolled-back transaction
    return TestClient(app)


def test_member_gets_company_and_roles(client, demo):
    token = make_token(demo["priya"], organizations=[demo["alias_ember"]])
    response = client.get(f"/companies/{demo['alias_ember']}/whoami", headers=bearer(token))
    assert response.status_code == 200
    body = response.json()
    assert body["roles"] == ["owner"]
    assert body["context"] == str(demo["ember"])  # check 4: row-level security is set
    assert body["companies_visible_in_memberships"] == 1


def test_dana_gets_the_role_of_the_company_in_the_url(client, demo):
    token = make_token(demo["dana"], organizations=[demo["alias_ember"], demo["alias_corner"]])
    ember = client.get(f"/companies/{demo['alias_ember']}/whoami", headers=bearer(token)).json()
    corner = client.get(f"/companies/{demo['alias_corner']}/whoami", headers=bearer(token)).json()
    assert ember["roles"] == ["ar"]
    assert corner["roles"] == ["ap"]


def test_several_roles_in_one_company(client, demo, connection):
    set_tenant_context(connection, company_id=demo["ember"])
    connection.execute(text("INSERT INTO companies.memberships (company_id, user_id, role) VALUES (:c, :u, 'ap')"),
                       {"c": demo["ember"], "u": demo["priya"]})
    token = make_token(demo["priya"], organizations=[demo["alias_ember"]])
    body = client.get(f"/companies/{demo['alias_ember']}/whoami", headers=bearer(token)).json()
    assert body["roles"] == ["ap", "owner"]


def test_in_keycloak_but_no_role_in_our_database_is_refused(client, demo):
    """Like Leo before his role is added: Keycloak lists the company, our database has no active role."""
    token = make_token(demo["maya"], organizations=[demo["alias_ember"]])
    response = client.get(f"/companies/{demo['alias_ember']}/whoami", headers=bearer(token))
    assert response.status_code == 403
    assert response.json()["detail"] == "You have no active role in this company"


def test_removed_membership_is_refused_immediately(client, demo, connection):
    set_tenant_context(connection, company_id=demo["ember"])
    connection.execute(text("UPDATE companies.memberships SET status = 'removed' WHERE user_id = :u"),
                       {"u": demo["priya"]})
    token = make_token(demo["priya"], organizations=[demo["alias_ember"]])  # token itself is still valid
    assert client.get(f"/companies/{demo['alias_ember']}/whoami", headers=bearer(token)).status_code == 403


def test_suspended_company_is_refused(client, demo, connection):
    set_tenant_context(connection, company_id=demo["ember"])
    connection.execute(text("UPDATE companies.companies SET status = 'suspended' WHERE id = :c"),
                       {"c": demo["ember"]})
    token = make_token(demo["priya"], organizations=[demo["alias_ember"]])
    response = client.get(f"/companies/{demo['alias_ember']}/whoami", headers=bearer(token))
    assert response.status_code == 403
    assert response.json()["detail"] == "This company is suspended"
