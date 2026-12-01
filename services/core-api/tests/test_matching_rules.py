"""The three-way match rule on its own (no database)."""

import uuid
from decimal import Decimal as D

from app.modules.payables.matching import match_line
from app.modules.purchasing.public import LineForMatching

TOLERANCE = D("2")


def po_line(ordered="100", price="10.00", received="100"):
    return LineForMatching(uuid.uuid4(), 1, "Beans", D(ordered), "kg", D(price), D(received))


def test_everything_agrees():
    result = match_line(D("100"), D("10.00"), po_line(), D(0), TOLERANCE)
    assert (result.status, result.matched_quantity, result.payable_amount) == ("matched", D("100"), D("1000.00"))


def test_pay_only_what_was_received():
    result = match_line(D("100"), D("10.00"), po_line(received="60"), D(0), TOLERANCE)
    assert (result.status, result.matched_quantity, result.payable_amount) == ("not_received", D("60"), D("600.00"))
    assert "only 60 received" in result.note


def test_quantity_already_billed_on_another_invoice_is_not_paid_twice():
    result = match_line(D("50"), D("10.00"), po_line(received="100"), D("80"), TOLERANCE)
    assert (result.status, result.matched_quantity, result.payable_amount) == ("not_received", D("20"), D("200.00"))


def test_price_within_tolerance_is_accepted_at_the_billed_price():
    result = match_line(D("100"), D("10.20"), po_line(), D(0), TOLERANCE)  # exactly 2% above
    assert (result.status, result.payable_amount) == ("matched", D("1020.00"))


def test_price_above_tolerance_is_an_exception_paid_at_the_po_price():
    result = match_line(D("100"), D("10.50"), po_line(), D(0), TOLERANCE)
    assert (result.status, result.payable_amount, result.po_unit_price) == ("price_over", D("1000.00"), D("10.00"))
    assert "5.0% above" in result.note


def test_a_line_that_is_not_on_the_po_pays_nothing():
    result = match_line(D("1"), D("99"), None, D(0), TOLERANCE)
    assert (result.status, result.payable_amount) == ("not_on_po", D(0))
