"""What other modules may use from the payables module (ADR 0004, rule 2).

- The sales module calls receive_customer_invoice() when a seller issues an invoice to a *connected* customer,
  and withdraw_customer_invoice() when the seller cancels it. Both write with the buyer as the context
  (on_behalf_of): the supplier invoice is the buyer's record.
- The purchasing module calls rematch_purchase_order() after a delivery is recorded, so an invoice that was
  waiting for the goods can become matched.
"""

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import Connection, func, select, update
from sqlalchemy.exc import IntegrityError

from app.modules.partners.public import find_connected_partner, get_partner
from app.modules.payables import repositories
from app.modules.payables.matching import amount_to_pay, rematch
from app.modules.payables.models import SupplierInvoice
from app.modules.purchasing.public import find_order_id, get_order_for_matching
from app.shared.tenancy import on_behalf_of


class HandoffRefused(Exception):
    """The buyer's side cannot take the invoice; the message is safe to show the seller."""


@dataclass(frozen=True)
class IncomingInvoiceLine:
    purchase_order_line_id: uuid.UUID | None
    description: str
    quantity: Decimal
    unit: str
    unit_price: Decimal


@dataclass(frozen=True)
class IncomingInvoice:
    """A seller's issued invoice, as the connected buyer receives it."""

    invoice_id: uuid.UUID
    number: str                    # the seller's invoice number, e.g. INV-2026-0001
    seller_company_id: uuid.UUID
    purchase_order_id: uuid.UUID   # the buyer's PO the seller's order came from
    currency: str
    invoice_date: date
    due_date: date
    notes: str | None
    lines: tuple[IncomingInvoiceLine, ...]


def receive_customer_invoice(connection: Connection, buyer_company_id: uuid.UUID, invoice: IncomingInvoice) -> str:
    """Create the buyer's supplier invoice and match it at once. Returns its status (matched or exception)."""
    with on_behalf_of(connection, buyer_company_id):
        supplier = find_connected_partner(connection, invoice.seller_company_id)
        if supplier is None:
            raise HandoffRefused("This customer is not connected with your company any more")
        order = get_order_for_matching(connection, invoice.purchase_order_id)
        if order is None or not order.invoiceable:
            raise HandoffRefused("The customer's purchase order is no longer open for invoicing")
        created = repositories.create_invoice(connection, {
            "company_id": buyer_company_id,
            "number": repositories.next_number(connection),
            "supplier_invoice_number": invoice.number,
            "partner_id": supplier.id,
            "supplier_name": supplier.name,
            "purchase_order_id": order.id,
            "purchase_order_number": order.number,
            "currency": invoice.currency,
            "invoice_date": invoice.invoice_date,
            "due_date": invoice.due_date,
            "notes": invoice.notes,
            "source_company_id": invoice.seller_company_id,
            "source_invoice_id": invoice.invoice_id,
            "channel": "supplysense",
        }, [{"purchase_order_line_id": line.purchase_order_line_id, "description": line.description,
             "quantity": line.quantity, "unit": line.unit, "unit_price": line.unit_price} for line in invoice.lines])
        return rematch(connection, created.id)


def withdraw_customer_invoice(connection: Connection, buyer_company_id: uuid.UUID, source_invoice_id: uuid.UUID) -> bool:
    """The seller cancelled their invoice: cancel the buyer's copy, unless it is already paid (returns False)."""
    with on_behalf_of(connection, buyer_company_id):
        invoice = repositories.find_by_source(connection, source_invoice_id, lock=True)
        if invoice is None or invoice.status in ("cancelled", "rejected"):
            return True
        if invoice.status == "paid":
            return False
        connection.execute(update(SupplierInvoice).where(SupplierInvoice.id == invoice.id)
                           .values(status="cancelled", updated_at=func.now()))
    return True


def rematch_purchase_order(connection: Connection, po_id: uuid.UUID) -> None:
    """Match the current company's open invoices for this PO again (for example after a delivery)."""
    for invoice_id in repositories.open_invoice_ids_for_order(connection, po_id):
        rematch(connection, invoice_id)


def rematch_open_invoices(connection: Connection) -> int:
    """Match every open invoice of the current company (used by the demo data script). Returns how many."""
    ids = [row.id for row in repositories.list_invoices(connection, None, None)
           if row.status in ("received", "matched", "exception")]
    for invoice_id in reversed(ids):  # oldest first
        rematch(connection, invoice_id)
    return len(ids)


@dataclass(frozen=True)
class InvoiceForDispute:
    id: uuid.UUID
    number: str
    status: str
    supplier_name: str
    supplier_invoice_number: str
    purchase_order_number: str
    currency: str
    invoice_total: Decimal
    payable_total: Decimal
    seller_company_id: uuid.UUID | None   # set only for a connected supplier's invoice
    seller_invoice_id: uuid.UUID | None


def get_invoice_for_dispute(connection: Connection, invoice_id: uuid.UUID) -> InvoiceForDispute | None:
    """One of the current company's supplier invoices, with what a dispute needs to know."""
    row = repositories.get_invoice(connection, invoice_id)
    if row is None:
        return None
    return InvoiceForDispute(row.id, row.number, row.status, row.supplier_name, row.supplier_invoice_number,
                             row.purchase_order_number, row.currency, row.invoice_total, amount_to_pay(row),
                             row.source_company_id, row.source_invoice_id)


def apply_credit(connection: Connection, buyer_company_id: uuid.UUID, invoice_id: uuid.UUID, credit: Decimal) -> None:
    """A dispute agreed a credit on this invoice: the buyer owes that much less, and it is matched again."""
    with on_behalf_of(connection, buyer_company_id):
        connection.execute(update(SupplierInvoice).where(SupplierInvoice.id == invoice_id)
                           .values(credited_amount=credit, updated_at=func.now()))
        rematch(connection, invoice_id)


# Invoices from a supplier's own system (partner API) -------------------------------

class AlreadyRecorded(ValueError):
    """The supplier sent an invoice number it had already sent."""


@dataclass(frozen=True)
class ApiInvoiceLine:
    line_no: int          # the line on our purchase order
    quantity: Decimal
    unit_price: Decimal


def receive_api_invoice(connection: Connection, *, company_id: uuid.UUID, partner_id: uuid.UUID, purchase_order_number: str,
                        invoice_number: str, invoice_date: date, due_date: date | None, notes: str | None,
                        lines: list[ApiInvoiceLine]) -> tuple[uuid.UUID, str, str]:
    """A bill sent by a supplier's own system against one of our purchase orders.

    It becomes a supplier invoice that is matched at once (three-way match) and waits for AP to approve, exactly
    like one typed in. Runs with the buying company as the context (from the API key). Raises LookupError if the
    PO is not one of ours to this supplier, ValueError (AlreadyRecorded for a repeat) with a message safe to show.
    Returns (id, our number, status).
    """
    supplier = get_partner(connection, partner_id)
    if supplier is None or not supplier.active or not supplier.is_supplier:
        raise ValueError("You are not set up as a supplier of this company")
    if supplier.connected:
        raise ValueError("You are connected on SupplySense: send invoices there instead")
    po_id = find_order_id(connection, purchase_order_number)
    order = get_order_for_matching(connection, po_id) if po_id else None
    if order is None or order.partner_id != partner_id:
        raise LookupError(f"No purchase order {purchase_order_number} was sent to you")
    if not order.invoiceable:
        raise ValueError(f"{order.number} is not open for invoicing")

    by_line_no = {line.line_no: line for line in order.lines.values()}
    rows = []
    for line in lines:
        po_line = by_line_no.get(line.line_no)
        if po_line is None:
            raise ValueError(f"Line {line.line_no} is not on {order.number}")
        rows.append({"purchase_order_line_id": po_line.id, "description": po_line.description,
                     "quantity": line.quantity, "unit": po_line.unit, "unit_price": line.unit_price})

    savepoint = connection.begin_nested()
    try:
        created = repositories.create_invoice(connection, {
            "company_id": company_id,
            "number": repositories.next_number(connection),
            "supplier_invoice_number": invoice_number.strip(),
            "partner_id": partner_id,
            "supplier_name": order.supplier_name,
            "purchase_order_id": order.id,
            "purchase_order_number": order.number,
            "currency": order.currency,
            "invoice_date": invoice_date,
            "due_date": due_date or invoice_date + timedelta(days=supplier.payment_terms_days),
            "notes": notes,
            "channel": "api",
        }, rows)
        savepoint.commit()
    except IntegrityError as error:
        savepoint.rollback()
        if "uq_supplier_invoices_supplier_number" in str(error):
            raise AlreadyRecorded(f"Invoice {invoice_number} was already received") from None
        if "due_after_invoice" in str(error):
            raise ValueError("The due date cannot be before the invoice date") from None
        raise
    return created.id, created.number, rematch(connection, created.id)


_PARTNER_VIEW = (SupplierInvoice.id, SupplierInvoice.number, SupplierInvoice.supplier_invoice_number,
                 SupplierInvoice.purchase_order_number, SupplierInvoice.status, SupplierInvoice.currency,
                 SupplierInvoice.invoice_total, SupplierInvoice.paid_amount, SupplierInvoice.rejection_reason,
                 SupplierInvoice.created_at)


def invoice_for_partner(connection: Connection, invoice_id: uuid.UUID, partner_id: uuid.UUID) -> dict | None:
    """What a supplier may see of its own invoice: our number, status and what will be paid (current company)."""
    row = connection.execute(select(*_PARTNER_VIEW).where(SupplierInvoice.id == invoice_id,
                                                          SupplierInvoice.partner_id == partner_id)).first()
    return dict(row._mapping) if row else None


def invoices_for_partner(connection: Connection, partner_id: uuid.UUID, limit: int = 20) -> list[dict]:
    """A supplier's own recent invoices (any channel), newest first."""
    rows = connection.execute(select(*_PARTNER_VIEW).where(SupplierInvoice.partner_id == partner_id)
                              .order_by(SupplierInvoice.created_at.desc()).limit(limit)).all()
    return [dict(row._mapping) for row in rows]
