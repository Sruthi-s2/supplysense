"""Database fixtures for tests that talk to the local PostgreSQL as the restricted core_app account.

The connection address is CORE_API_TEST_DATABASE_URL if set; otherwise it is built from deploy/local/.env.
Every test runs inside a transaction that is rolled back at the end, so no test data is ever kept.
"""

import os
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from app.shared.tenancy import set_tenant_context

ENV_FILE = Path(__file__).resolve().parents[4] / "deploy" / "local" / ".env"


def _read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip("'\"")
    return values


def _database_url() -> str | None:
    if os.environ.get("CORE_API_TEST_DATABASE_URL"):
        return os.environ["CORE_API_TEST_DATABASE_URL"]
    env = _read_env(ENV_FILE)
    if "CORE_DB_APP_PASSWORD" not in env:
        return None
    database = env.get("POSTGRES_DB", "supplysense")
    return f"postgresql+psycopg://core_app:{env['CORE_DB_APP_PASSWORD']}@localhost:5432/{database}"


@pytest.fixture(scope="session")
def engine():
    url = _database_url()
    if not url:
        pytest.skip("No database settings: set CORE_API_TEST_DATABASE_URL or deploy/local/.env")
    engine = create_engine(url, connect_args={"connect_timeout": 3})
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as error:  # noqa: BLE001
        pytest.skip(f"Local PostgreSQL not reachable ({error.__class__.__name__}); start deploy/local first")
    yield engine
    engine.dispose()


@pytest.fixture
def connection(engine):
    """A connection inside a transaction that is always rolled back."""
    with engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


# Demo data, mirroring the real demo: Ember Roasters (Priya, owner), Corner Cup Cafes (Maya, AP),
# and Dana with a role in each. Created inside the rolled-back test transaction.

def _insert_company(connection, company_id, alias, name):
    set_tenant_context(connection, company_id=company_id)
    connection.execute(
        text("INSERT INTO companies.companies (id, keycloak_org_id, alias, name) VALUES (:id, :kc, :alias, :name)"),
        {"id": company_id, "kc": f"kc-{company_id}", "alias": alias, "name": name},
    )


def _insert_user(connection, user_id, name):
    connection.execute(
        text("INSERT INTO companies.users (id, email, display_name) VALUES (:id, :email, :name)"),
        {"id": user_id, "email": f"{name.lower()}-{user_id}@test.example", "name": name},
    )


def _insert_membership(connection, company_id, user_id, role):
    set_tenant_context(connection, company_id=company_id)
    connection.execute(
        text("INSERT INTO companies.memberships (company_id, user_id, role) VALUES (:c, :u, :r)"),
        {"c": company_id, "u": user_id, "r": role},
    )


@pytest.fixture
def demo(connection):
    """Ids of the test companies and people, plus the companies' aliases (alias_ember, alias_corner)."""
    suffix = uuid.uuid4().hex[:8]  # unique aliases, so tests never clash with real demo data
    ids = {name: uuid.uuid4() for name in ("ember", "corner", "priya", "maya", "dana")}

    _insert_company(connection, ids["ember"], f"test-ember-{suffix}", "Ember Roasters (test)")
    _insert_company(connection, ids["corner"], f"test-corner-{suffix}", "Corner Cup Cafes (test)")
    for person in ("priya", "maya", "dana"):
        _insert_user(connection, ids[person], person.capitalize())

    _insert_membership(connection, ids["ember"], ids["priya"], "owner")
    _insert_membership(connection, ids["ember"], ids["dana"], "ar")
    _insert_membership(connection, ids["corner"], ids["maya"], "ap")
    _insert_membership(connection, ids["corner"], ids["dana"], "ap")

    set_tenant_context(connection, company_id=ids["corner"])
    connection.execute(
        text("INSERT INTO companies.role_settings (company_id, role, setting, value) "
             "VALUES (:c, 'ap', 'payment_approval_limit', '{\"amount\": 1000}')"),
        {"c": ids["corner"]},
    )
    ids["alias_ember"] = f"test-ember-{suffix}"
    ids["alias_corner"] = f"test-corner-{suffix}"
    return ids
