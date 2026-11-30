"""Partners module and the company directory, checked in the real database as the restricted core_app account.

Uses the demo companies from conftest.py (Ember Roasters, Corner Cup Cafes) plus a third company.
Everything is rolled back after each test.
"""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.shared.tenancy import set_tenant_context

pytestmark = pytest.mark.db


def _insert_partner(connection, company_id, name, *, customer=True, supplier=False, linked=None, status="offline"):
    set_tenant_context(connection, company_id=company_id)
    return connection.execute(
        text("INSERT INTO partners.partners (company_id, name, is_customer, is_supplier, linked_company_id, "
             "connection_status) VALUES (:c, :n, :cu, :su, :l, :s) RETURNING id"),
        {"c": company_id, "n": name, "cu": customer, "su": supplier, "l": linked, "s": status},
    ).scalar_one()


def _rejected(connection, statement, params, match):
    savepoint = connection.begin_nested()
    with pytest.raises((DBAPIError, IntegrityError), match=match):
        connection.execute(text(statement), params)
    savepoint.rollback()


@pytest.fixture
def third(connection):
    """A company that has nothing to do with Ember or Corner Cup."""
    company_id = uuid.uuid4()
    set_tenant_context(connection, company_id=company_id)
    connection.execute(
        text("INSERT INTO companies.companies (id, keycloak_org_id, alias, name) VALUES (:id, :kc, :a, 'Third Co')"),
        {"id": company_id, "kc": f"kc-{company_id}", "a": f"test-third-{company_id.hex[:8]}"},
    )
    return company_id


# Directory -------------------------------------------------------------------

def test_directory_shows_every_active_company_without_any_context(connection, demo):
    set_tenant_context(connection)  # no company, no user
    rows = connection.execute(
        text("SELECT alias, name FROM companies.directory WHERE alias IN (:a, :b)"),
        {"a": demo["alias_ember"], "b": demo["alias_corner"]},
    ).all()
    assert {row.alias for row in rows} == {demo["alias_ember"], demo["alias_corner"]}


def test_directory_follows_renames_and_suspensions(connection, demo):
    set_tenant_context(connection, company_id=demo["ember"])
    connection.execute(text("UPDATE companies.companies SET name = 'Ember Coffee' WHERE id = :c"), {"c": demo["ember"]})
    name = connection.execute(text("SELECT name FROM companies.directory WHERE company_id = :c"), {"c": demo["ember"]})
    assert name.scalar_one() == "Ember Coffee"

    connection.execute(text("UPDATE companies.companies SET status = 'suspended' WHERE id = :c"), {"c": demo["ember"]})
    gone = connection.execute(text("SELECT count(*) FROM companies.directory WHERE company_id = :c"), {"c": demo["ember"]})
    assert gone.scalar_one() == 0


def test_app_account_cannot_write_the_directory(connection, demo):
    _rejected(connection, "UPDATE companies.directory SET name = 'Hacked' WHERE company_id = :c",
              {"c": demo["corner"]}, "permission denied")


# Partners --------------------------------------------------------------------

def test_each_company_sees_only_its_own_partners(connection, demo):
    _insert_partner(connection, demo["ember"], "Highland Coffee Growers", customer=False, supplier=True)
    _insert_partner(connection, demo["corner"], "Dairy Fresh Co", customer=False, supplier=True)

    set_tenant_context(connection, company_id=demo["ember"])
    names = {row[0] for row in connection.execute(text("SELECT name FROM partners.partners"))}
    assert names == {"Highland Coffee Growers"}


def test_cannot_create_a_partner_for_another_company(connection, demo):
    set_tenant_context(connection, company_id=demo["ember"])
    _rejected(connection, "INSERT INTO partners.partners (company_id, name, is_customer) VALUES (:c, 'X', true)",
              {"c": demo["corner"]}, "row-level security")


def test_partner_must_be_customer_or_supplier(connection, demo):
    set_tenant_context(connection, company_id=demo["ember"])
    _rejected(connection, "INSERT INTO partners.partners (company_id, name) VALUES (:c, 'Nobody')",
              {"c": demo["ember"]}, "ck_partners_customer_or_supplier")


def test_link_must_match_connection_status(connection, demo):
    set_tenant_context(connection, company_id=demo["ember"])
    _rejected(connection, "INSERT INTO partners.partners (company_id, name, is_customer, connection_status) "
              "VALUES (:c, 'X', true, 'connected')", {"c": demo["ember"]}, "ck_partners_link_matches_status")
    _rejected(connection, "INSERT INTO partners.partners (company_id, name, is_customer, linked_company_id) "
              "VALUES (:c, 'X', true, :l)", {"c": demo["ember"], "l": demo["corner"]}, "ck_partners_link_matches_status")


def test_one_company_can_be_both_customer_and_supplier(connection, demo):
    partner_id = _insert_partner(connection, demo["ember"], "Corner Cup Cafes", customer=True, supplier=True,
                                 linked=demo["corner"], status="invited")
    row = connection.execute(text("SELECT is_customer, is_supplier FROM partners.partners WHERE id = :p"),
                             {"p": partner_id}).one()
    assert row.is_customer and row.is_supplier


# Connection requests ---------------------------------------------------------

def _request(connection, demo):
    partner_id = _insert_partner(connection, demo["ember"], "Corner Cup Cafes", customer=True, supplier=True,
                                 linked=demo["corner"], status="invited")
    set_tenant_context(connection, company_id=demo["ember"], user_id=demo["priya"])
    return connection.execute(
        text("INSERT INTO partners.connection_requests (from_company_id, to_company_id, from_partner_id, "
             "as_customer, as_supplier, created_by) VALUES (:f, :t, :p, true, true, :u) RETURNING id"),
        {"f": demo["ember"], "t": demo["corner"], "p": partner_id, "u": demo["priya"]},
    ).scalar_one()


def test_a_request_is_visible_to_both_companies_and_nobody_else(connection, demo, third):
    request_id = _request(connection, demo)
    for company, visible in ((demo["ember"], 1), (demo["corner"], 1), (third, 0)):
        set_tenant_context(connection, company_id=company)
        count = connection.execute(text("SELECT count(*) FROM partners.connection_requests WHERE id = :r"),
                                   {"r": request_id}).scalar_one()
        assert count == visible


def test_only_the_sender_can_create_a_request(connection, demo):
    partner_id = _insert_partner(connection, demo["ember"], "Corner Cup Cafes", linked=demo["corner"], status="invited")
    set_tenant_context(connection, company_id=demo["corner"])  # pretending to send on Ember's behalf
    _rejected(connection,
              "INSERT INTO partners.connection_requests (from_company_id, to_company_id, from_partner_id, "
              "as_customer, created_by) VALUES (:f, :t, :p, true, :u)",
              {"f": demo["ember"], "t": demo["corner"], "p": partner_id, "u": demo["maya"]}, "row-level security")


def test_the_receiver_can_answer_a_request(connection, demo):
    request_id = _request(connection, demo)
    set_tenant_context(connection, company_id=demo["corner"], user_id=demo["maya"])
    updated = connection.execute(
        text("UPDATE partners.connection_requests SET status = 'accepted', responded_by = :u, responded_at = now() "
             "WHERE id = :r"), {"r": request_id, "u": demo["maya"]}).rowcount
    assert updated == 1


def test_only_one_open_request_between_two_companies(connection, demo):
    _request(connection, demo)
    partner_id = connection.execute(text("SELECT id FROM partners.partners LIMIT 1")).scalar_one()
    _rejected(connection,
              "INSERT INTO partners.connection_requests (from_company_id, to_company_id, from_partner_id, "
              "as_customer, created_by) VALUES (:f, :t, :p, true, :u)",
              {"f": demo["ember"], "t": demo["corner"], "p": partner_id, "u": demo["priya"]},
              "uq_connection_requests_pending_pair")
