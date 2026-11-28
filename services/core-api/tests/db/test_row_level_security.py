"""Proves the database itself keeps companies apart (ADR 0003), using the restricted core_app account.

Test data (the "demo" fixture in conftest.py) mirrors the demo companies and people.
Everything is rolled back after each test.
"""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.shared.tenancy import set_tenant_context

pytestmark = pytest.mark.db


def _company_ids(connection, table, column="company_id"):
    return {row[0] for row in connection.execute(text(f"SELECT {column} FROM companies.{table}"))}


def test_priya_in_ember_sees_only_ember(connection, demo):
    set_tenant_context(connection, company_id=demo["ember"], user_id=demo["priya"])

    # No WHERE clause on purpose: the database filters on its own.
    assert _company_ids(connection, "memberships") == {demo["ember"]}
    assert _company_ids(connection, "companies", column="id") == {demo["ember"]}
    assert _company_ids(connection, "role_settings") == set()


def test_dana_before_choosing_a_company_sees_only_her_own_memberships(connection, demo):
    set_tenant_context(connection, user_id=demo["dana"])

    rows = connection.execute(text("SELECT company_id, user_id FROM companies.memberships")).all()
    assert len(rows) == 2
    assert {row.user_id for row in rows} == {demo["dana"]}
    assert _company_ids(connection, "companies", column="id") == {demo["ember"], demo["corner"]}
    assert _company_ids(connection, "role_settings") == set()  # settings need a chosen company


def test_dana_in_corner_cup_sees_corner_cup_colleagues_and_settings(connection, demo):
    set_tenant_context(connection, company_id=demo["corner"], user_id=demo["dana"])

    names = {row[0] for row in connection.execute(text("SELECT display_name FROM companies.users"))}
    assert names == {"Maya", "Dana"}  # Priya works at Ember only
    assert _company_ids(connection, "role_settings") == {demo["corner"]}


def test_no_context_sees_nothing(connection, demo):
    set_tenant_context(connection)

    for table in ("companies", "users", "memberships", "role_settings"):
        count = connection.execute(text(f"SELECT count(*) FROM companies.{table}")).scalar_one()
        assert count == 0, table


def test_cannot_write_into_another_company(connection, demo):
    set_tenant_context(connection, company_id=demo["ember"], user_id=demo["priya"])

    savepoint = connection.begin_nested()
    with pytest.raises(DBAPIError, match="row-level security"):
        connection.execute(
            text("INSERT INTO companies.memberships (company_id, user_id, role) VALUES (:c, :u, 'admin')"),
            {"c": demo["corner"], "u": demo["priya"]},
        )
    savepoint.rollback()

    updated = connection.execute(
        text("UPDATE companies.companies SET name = 'hacked' WHERE id = :c"), {"c": demo["corner"]}
    ).rowcount
    assert updated == 0  # Corner Cup's row is invisible, so nothing is changed


def test_app_account_cannot_switch_off_row_level_security(connection, demo):
    savepoint = connection.begin_nested()
    with pytest.raises(DBAPIError, match="must be owner"):
        connection.execute(text("ALTER TABLE companies.memberships DISABLE ROW LEVEL SECURITY"))
    savepoint.rollback()

    savepoint = connection.begin_nested()
    connection.execute(text("SET LOCAL row_security = off"))
    with pytest.raises(DBAPIError, match="row-level security"):
        connection.execute(text("SELECT count(*) FROM companies.memberships")).scalar_one()
    savepoint.rollback()


def test_context_does_not_outlive_the_transaction(engine):
    """SET LOCAL semantics: a pooled connection never carries the previous request's company."""
    with engine.connect() as connection:
        with connection.begin():
            set_tenant_context(connection, company_id=uuid.uuid4())
            assert connection.execute(text("SELECT tenancy.current_company_id()")).scalar_one() is not None
        with connection.begin():
            assert connection.execute(text("SELECT tenancy.current_company_id()")).scalar_one() is None
