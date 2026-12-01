"""What other modules may use from the payables module (ADR 0004, rule 2).

- The sales module calls receive_customer_invoice() when a seller issues an invoice to a *connected* customer,
  and withdraw_customer_invoice() when the seller cancels it. Both write with the buyer as the context
  (on_behalf_of): the supplier invoice is the buyer's record.
- The purchasing module calls rematch_purchase_order() after a delivery is recorded, so an invoice that was
  waiting for the goods can become matched.
"""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import Connection, func, update

from app.modules.partners.public import find_connected_partner
from app.modules.payables import repositories
from app.modules.payables.matching import amount_to_pay, rematch
from app.modules.payables.models import SupplierInvoice
from app.modules.purchasing.public import get_order_for_matching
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
