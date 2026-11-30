"""Sales tables in the real database, as the restricted core_app account (rolled back after each test)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.shared.tenancy import set_tenant_context

pytestmark = pytest.mark.db


def next_number(connection, doc_type="SO"):
    return connection.execute(text("SELECT sales.next_number(:t)"), {"t": doc_type}).scalar_one()


def create_order(connection, company_id, user_id, lines=()):
    set_tenant_context(connection, company_id=company_id, user_id=user_id)
    order_id = connection.execute(
        text("INSERT INTO sales.sales_orders (company_id, number, partner_id, customer_name, created_by) "
             "VALUES (:c, :n, :p, 'Corner Cup Cafes', :u) RETURNING id"),
        {"c": company_id, "n": next_number(connection), "p": uuid.uuid4(), "u": user_id},
    ).scalar_one()
    line_ids = []
    for number, (description, quantity, price) in enumerate(lines, start=1):
        line_ids.append(connection.execute(
            text("INSERT INTO sales.sales_order_lines (company_id, sales_order_id, line_no, description, quantity, "
                 "unit, unit_price) VALUES (:c, :so, :no, :d, :q, 'kg', :p) RETURNING id"),
            {"c": company_id, "so": order_id, "no": number, "d": description, "q": quantity, "p": price},
        ).scalar_one())
    return order_id, line_ids


def total(connection, table, row_id):
    return connection.execute(text(f"SELECT total FROM sales.{table} WHERE id = :id"), {"id": row_id}).scalar_one()


def insert_or_fail(connection, sql, params, error, match):
    savepoint = connection.begin_nested()
    with pytest.raises(error, match=match):
        connection.execute(text(sql), params)
    savepoint.rollback()


def test_numbers_count_up_per_company_and_type(connection, demo):
    year = date.today().year
    set_tenant_context(connection, company_id=demo["ember"])
    assert (next_number(connection), next_number(connection)) == (f"SO-{year}-0001", f"SO-{year}-0002")
    assert next_number(connection, "INV") == f"INV-{year}-0001"

    set_tenant_context(connection, company_id=demo["corner"])
    assert next_number(connection) == f"SO-{year}-0001"


def test_order_and_invoice_totals_follow_the_lines(connection, demo):
    order_id, lines = create_order(connection, demo["ember"], demo["priya"],
                                   [("Ethiopian beans", "100", "10.00"), ("Decaf beans", "20", "12.505")])
    assert total(connection, "sales_orders", order_id) == Decimal("1250.10")

    connection.execute(text("UPDATE sales.sales_order_lines SET quantity = 50 WHERE id = :id"), {"id": lines[0]})
    assert total(connection, "sales_orders", order_id) == Decimal("750.10")

    invoice_id = connection.execute(
        text("INSERT INTO sales.customer_invoices (company_id, number, sales_order_id, partner_id, customer_name, "
             "due_date, created_by) VALUES (:c, :n, :so, :p, 'Corner Cup Cafes', :due, :u) RETURNING id"),
        {"c": demo["ember"], "n": next_number(connection, "INV"), "so": order_id, "p": uuid.uuid4(),
         "due": date.today() + timedelta(days=30), "u": demo["priya"]},
    ).scalar_one()
    connection.execute(
        text("INSERT INTO sales.customer_invoice_lines (company_id, invoice_id, line_no, sales_order_line_id, "
             "description, quantity, unit_price) VALUES (:c, :i, 1, :l, 'Ethiopian beans', 50, 10)"),
        {"c": demo["ember"], "i": invoice_id, "l": lines[0]},
    )
    assert total(connection, "customer_invoices", invoice_id) == Decimal("500.00")


def test_an_order_from_a_customer_po_is_stored_once(connection, demo):
    set_tenant_context(connection, company_id=demo["ember"])
    po_id = uuid.uuid4()
    sql = ("INSERT INTO sales.sales_orders (company_id, number, partner_id, customer_name, source_company_id, "
           "source_purchase_order_id) VALUES (:c, :n, :p, 'Corner Cup Cafes', :src, :po)")
    params = {"c": demo["ember"], "p": uuid.uuid4(), "src": demo["corner"], "po": po_id}
    connection.execute(text(sql), {**params, "n": next_number(connection)})  # arrived: no created_by needed
    insert_or_fail(connection, sql, {**params, "n": next_number(connection)}, IntegrityError,
                   "uq_sales_orders_company_id_source_purchase_order_id")


def test_an_order_needs_a_creator_or_a_source(connection, demo):
    set_tenant_context(connection, company_id=demo["ember"])
    insert_or_fail(
        connection,
        "INSERT INTO sales.sales_orders (company_id, number, partner_id, customer_name) VALUES (:c, :n, :p, 'X')",
        {"c": demo["ember"], "n": next_number(connection), "p": uuid.uuid4()},
        IntegrityError, "ck_sales_orders_has_origin")


def test_another_company_cannot_see_or_write_sales(connection, demo):
    order_id, _ = create_order(connection, demo["ember"], demo["priya"], [("Beans", "1", "1")])

    set_tenant_context(connection, company_id=demo["corner"], user_id=demo["maya"])
    for table in ("sales_orders", "sales_order_lines", "customer_invoices", "document_numbers"):
        assert connection.execute(text(f"SELECT count(*) FROM sales.{table}")).scalar_one() == 0

    insert_or_fail(
        connection,
        "INSERT INTO sales.sales_order_lines (company_id, sales_order_id, line_no, description, quantity, unit_price) "
        "VALUES (:c, :so, 9, 'sneaky', 1, 1)",
        {"c": demo["ember"], "so": order_id}, DBAPIError, "row-level security")


def test_lines_and_dates_must_make_sense(connection, demo):
    order_id, _ = create_order(connection, demo["ember"], demo["priya"])
    for quantity, price, rule in (("0", "1", "ck_sales_order_lines_quantity_positive"),
                                  ("1", "-1", "ck_sales_order_lines_unit_price_positive")):
        insert_or_fail(
            connection,
            "INSERT INTO sales.sales_order_lines (company_id, sales_order_id, line_no, description, quantity, "
            "unit_price) VALUES (:c, :so, 1, 'x', :q, :p)",
            {"c": demo["ember"], "so": order_id, "q": quantity, "p": price}, IntegrityError, rule)

    insert_or_fail(
        connection,
        "INSERT INTO sales.customer_invoices (company_id, number, sales_order_id, partner_id, customer_name, "
        "invoice_date, due_date, created_by) VALUES (:c, 'INV-X', :so, :p, 'X', :d, :due, :u)",
        {"c": demo["ember"], "so": order_id, "p": uuid.uuid4(), "d": date(2026, 12, 1), "due": date(2026, 11, 1),
         "u": demo["priya"]},
        IntegrityError, "ck_customer_invoices_due_after_invoice")
