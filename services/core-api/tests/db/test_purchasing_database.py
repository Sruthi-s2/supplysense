"""Purchasing tables in the real database, as the restricted core_app account (rolled back after each test)."""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.shared.tenancy import set_tenant_context

pytestmark = pytest.mark.db


def next_number(connection, doc_type="PO"):
    return connection.execute(text("SELECT purchasing.next_number(:t)"), {"t": doc_type}).scalar_one()


def create_po(connection, company_id, user_id, lines=()):
    set_tenant_context(connection, company_id=company_id, user_id=user_id)
    po_id = connection.execute(
        text("INSERT INTO purchasing.purchase_orders (company_id, number, partner_id, supplier_name, created_by) "
             "VALUES (:c, :n, :p, 'Ember Roasters', :u) RETURNING id"),
        {"c": company_id, "n": next_number(connection), "p": uuid.uuid4(), "u": user_id},
    ).scalar_one()
    line_ids = []
    for number, (description, quantity, price) in enumerate(lines, start=1):
        line_ids.append(connection.execute(
            text("INSERT INTO purchasing.purchase_order_lines (company_id, purchase_order_id, line_no, description, "
                 "quantity, unit, unit_price) VALUES (:c, :po, :no, :d, :q, 'kg', :p) RETURNING id"),
            {"c": company_id, "po": po_id, "no": number, "d": description, "q": quantity, "p": price},
        ).scalar_one())
    return po_id, line_ids


def total(connection, po_id):
    return connection.execute(text("SELECT total FROM purchasing.purchase_orders WHERE id = :id"), {"id": po_id}).scalar_one()


def test_numbers_count_up_per_company_and_year(connection, demo):
    year = date.today().year
    set_tenant_context(connection, company_id=demo["corner"])
    first, second = next_number(connection), next_number(connection)
    assert (first, second) == (f"PO-{year}-0001", f"PO-{year}-0002")
    assert next_number(connection, "GR") == f"GR-{year}-0001"  # each document type has its own count

    set_tenant_context(connection, company_id=demo["ember"])
    assert next_number(connection) == f"PO-{year}-0001"  # each company has its own count


def test_total_follows_the_lines(connection, demo):
    po_id, lines = create_po(connection, demo["corner"], demo["maya"],
                             [("Ethiopian beans", "100", "10.00"), ("Decaf beans", "20", "12.505")])
    assert total(connection, po_id) == Decimal("1250.10")  # 1000.00 + 250.10 (12.505 x 20, rounded)

    connection.execute(text("UPDATE purchasing.purchase_order_lines SET quantity = 50 WHERE id = :id"), {"id": lines[0]})
    assert total(connection, po_id) == Decimal("750.10")

    connection.execute(text("DELETE FROM purchasing.purchase_order_lines WHERE id = :id"), {"id": lines[1]})
    assert total(connection, po_id) == Decimal("500.00")


def test_received_quantity_follows_the_receipts(connection, demo):
    po_id, lines = create_po(connection, demo["corner"], demo["maya"], [("Ethiopian beans", "100", "10")])

    def receive(quantity):
        receipt = connection.execute(
            text("INSERT INTO purchasing.goods_receipts (company_id, number, purchase_order_id, created_by) "
                 "VALUES (:c, :n, :po, :u) RETURNING id"),
            {"c": demo["corner"], "n": next_number(connection, "GR"), "po": po_id, "u": demo["maya"]},
        ).scalar_one()
        connection.execute(
            text("INSERT INTO purchasing.goods_receipt_lines (company_id, goods_receipt_id, purchase_order_line_id, "
                 "quantity) VALUES (:c, :r, :l, :q)"),
            {"c": demo["corner"], "r": receipt, "l": lines[0], "q": quantity},
        )

    receive("60")
    receive("38")
    received = connection.execute(text("SELECT received_quantity FROM purchasing.purchase_order_lines WHERE id = :id"),
                                  {"id": lines[0]}).scalar_one()
    assert received == Decimal("98")  # 2 kg still missing: the three-way match will notice


def test_another_company_cannot_see_or_write_purchase_orders(connection, demo):
    po_id, _ = create_po(connection, demo["corner"], demo["maya"], [("Beans", "1", "1")])

    set_tenant_context(connection, company_id=demo["ember"], user_id=demo["priya"])
    for table in ("purchase_orders", "purchase_order_lines", "document_numbers"):
        assert connection.execute(text(f"SELECT count(*) FROM purchasing.{table}")).scalar_one() == 0

    savepoint = connection.begin_nested()
    with pytest.raises(DBAPIError, match="row-level security"):
        connection.execute(
            text("INSERT INTO purchasing.purchase_order_lines (company_id, purchase_order_id, line_no, description, "
                 "quantity, unit_price) VALUES (:c, :po, 9, 'sneaky', 1, 1)"), {"c": demo["corner"], "po": po_id})
    savepoint.rollback()


def test_lines_must_make_sense(connection, demo):
    po_id, _ = create_po(connection, demo["corner"], demo["maya"])
    for quantity, price, rule in (("0", "1", "ck_purchase_order_lines_quantity_positive"),
                                  ("1", "-1", "ck_purchase_order_lines_unit_price_positive")):
        savepoint = connection.begin_nested()
        with pytest.raises(IntegrityError, match=rule):
            connection.execute(
                text("INSERT INTO purchasing.purchase_order_lines (company_id, purchase_order_id, line_no, description, "
                     "quantity, unit_price) VALUES (:c, :po, 1, 'x', :q, :p)"),
                {"c": demo["corner"], "po": po_id, "q": quantity, "p": price})
        savepoint.rollback()
