"""The three-way match: what was ordered (PO), what arrived (goods receipts) and what is billed (invoice).

Two rules, both adjustable per company through role settings of the AP role:
  1. Pay only for what was received, and not already billed on another invoice.
  2. Accept a unit price up to the price tolerance above the PO price (default 2%). Above that, the line is an
     exception and the payable amount uses the PO price; a person decides what to do.

match_line() is the rule itself, with no database, so it is easy to test and to explain.
rematch() applies it to one stored invoice.
"""

import uuid
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import Connection, func

from app.modules.companies.public import role_setting
from app.modules.payables import repositories
from app.modules.purchasing.public import LineForMatching, get_order_for_matching
from app.shared.tenancy import current_context

DEFAULT_PRICE_TOLERANCE_PERCENT = Decimal("2")
OPEN_FOR_MATCHING = ("received", "matched", "exception")  # once approved, the result is frozen
CENT = Decimal("0.01")


@dataclass(frozen=True)
class LineMatch:
    status: str            # matched | not_received | price_over | not_on_po
    matched_quantity: Decimal
    payable_amount: Decimal
    po_unit_price: Decimal | None
    note: str | None


def _plain(value: Decimal) -> str:
    return f"{value.normalize():f}"


def match_line(quantity: Decimal, unit_price: Decimal, po_line: LineForMatching | None,
               billed_elsewhere: Decimal, tolerance_percent: Decimal) -> LineMatch:
    """Match one invoice line against its PO line. billed_elsewhere: quantity already matched on other invoices."""
    if po_line is None:
        return LineMatch("not_on_po", Decimal(0), Decimal(0), None, "Not a line of the purchase order")

    available = max(po_line.received_quantity - billed_elsewhere, Decimal(0))
    matched_quantity = min(quantity, available)
    price_limit = po_line.unit_price * (1 + tolerance_percent / 100)
    price_ok = unit_price <= price_limit
    pay_price = unit_price if price_ok else po_line.unit_price
    payable = (matched_quantity * pay_price).quantize(CENT, rounding=ROUND_HALF_UP)

    notes = []
    if not price_ok:
        over = ((unit_price / po_line.unit_price - 1) * 100).quantize(Decimal("0.1")) if po_line.unit_price else None
        notes.append(f"Price {_plain(unit_price)} is {over}% above the PO price {_plain(po_line.unit_price)} "
                     f"(tolerance {_plain(tolerance_percent)}%); payable uses the PO price")
    if matched_quantity < quantity:
        notes.append(f"Billed {_plain(quantity)} {po_line.unit}, but only {_plain(available)} received and not yet billed")

    status = "price_over" if not price_ok else "not_received" if matched_quantity < quantity else "matched"
    return LineMatch(status, matched_quantity, payable, po_line.unit_price, "; ".join(notes) or None)


def tolerance_percent(connection: Connection, company_id: uuid.UUID) -> Decimal:
    value = role_setting(connection, company_id, "ap", "price_tolerance_percent")
    return Decimal(str(value["percent"])) if value and "percent" in value else DEFAULT_PRICE_TOLERANCE_PERCENT


def rematch(connection: Connection, invoice_id: uuid.UUID) -> str:
    """Match an open invoice again (current company) and set matched/exception. Returns the invoice status."""
    invoice = repositories.get_invoice(connection, invoice_id, lock=True)
    if invoice.status not in OPEN_FOR_MATCHING:
        return invoice.status
    company_id, _ = current_context(connection)
    tolerance = tolerance_percent(connection, company_id)
    order = get_order_for_matching(connection, invoice.purchase_order_id)
    po_lines = order.lines if order else {}

    all_matched = True
    for line in repositories.get_lines(connection, invoice_id):
        po_line = po_lines.get(line.purchase_order_line_id) if line.purchase_order_line_id else None
        elsewhere = repositories.matched_elsewhere(connection, line.purchase_order_line_id, invoice_id) \
            if po_line else Decimal(0)
        result = match_line(line.quantity, line.unit_price, po_line, elsewhere, tolerance)
        repositories.update_line(connection, line.id, {
            "match_status": result.status, "matched_quantity": result.matched_quantity,
            "payable_amount": result.payable_amount, "po_unit_price": result.po_unit_price, "match_note": result.note,
        })
        all_matched = all_matched and result.status == "matched"

    # A credit note agreed in a dispute lowers what is owed: if what may be paid now covers the credited bill,
    # the difference is explained and the invoice counts as matched.
    totals = repositories.get_invoice(connection, invoice_id)
    explained = totals.credited_amount > 0 and totals.payable_total >= totals.invoice_total - totals.credited_amount
    status = "matched" if all_matched or explained else "exception"
    repositories.update_invoice(connection, invoice_id, {"status": status, "matched_at": func.now()})
    return status


def amount_to_pay(invoice) -> Decimal:
    """What will be paid: the matched amount, but never more than the bill after any agreed credit."""
    return min(invoice.payable_total, invoice.invoice_total - invoice.credited_amount)
