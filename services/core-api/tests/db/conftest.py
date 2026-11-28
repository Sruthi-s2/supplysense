"""Database fixtures for tests that talk to the local PostgreSQL as the restricted core_app account.

The connection address is CORE_API_TEST_DATABASE_URL if set; otherwise it is built from deploy/local/.env.
Every test runs inside a transaction that is rolled back at the end, so no test data is ever kept.
"""

import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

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
