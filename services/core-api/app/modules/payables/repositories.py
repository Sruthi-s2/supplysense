"""Database access for the payables module. Row-level security limits every query to the current company."""

import uuid
from decimal import Decimal

from sqlalchemy import Connection, func, insert, or_, select, text, update

from app.modules.payables.models import SupplierInvoice, SupplierInvoiceLine

INVOICE = SupplierInvoice.__table__.c
LINE = SupplierInvoiceLine.__table__.c
NOT_COUNTED = ("rejected", "cancelled")  # these invoices no longer claim any received quantity


def next_number(connection: Connection) -> str:
    return connection.execute(text("SELECT payables.next_number('SI')")).scalar_one()


def list_invoices(connection: Connection, status: str | None, search: str | None,
                  purchase_order_id: uuid.UUID | None = None):
    query = select(*INVOICE).order_by(SupplierInvoice.created_at.desc())
    if status:
        query = query.where(SupplierInvoice.status == status)
    if purchase_order_id:
        query = query.where(SupplierInvoice.purchase_order_id == purchase_order_id)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(or_(SupplierInvoice.number.ilike(pattern), SupplierInvoice.supplier_name.ilike(pattern),
                                SupplierInvoice.supplier_invoice_number.ilike(pattern),
                                SupplierInvoice.purchase_order_number.ilike(pattern)))
    return connection.execute(query).all()


def get_invoice(connection: Connection, invoice_id: uuid.UUID, *, lock: bool = False):
    query = select(*INVOICE).where(SupplierInvoice.id == invoice_id)
    if lock:
        query = query.with_for_update()
    return connection.execute(query).first()


def find_by_source(connection: Connection, source_invoice_id: uuid.UUID, *, lock: bool = False):
    query = select(*INVOICE).where(SupplierInvoice.source_invoice_id == source_invoice_id)
    if lock:
        query = query.with_for_update()
    return connection.execute(query).first()


def get_lines(connection: Connection, invoice_id: uuid.UUID):
    return connection.execute(
        select(*LINE).where(SupplierInvoiceLine.invoice_id == invoice_id).order_by(SupplierInvoiceLine.line_no)
    ).all()


def create_invoice(connection: Connection, values: dict, lines: list[dict]):
    invoice = connection.execute(insert(SupplierInvoice).values(**values).returning(*INVOICE)).one()
    connection.execute(insert(SupplierInvoiceLine), [
        {**line, "company_id": values["company_id"], "invoice_id": invoice.id, "line_no": number}
        for number, line in enumerate(lines, start=1)
    ])
    return invoice


def update_invoice(connection: Connection, invoice_id: uuid.UUID, values: dict) -> None:
    connection.execute(
        update(SupplierInvoice).where(SupplierInvoice.id == invoice_id).values(**values, updated_at=func.now())
    )


def update_line(connection: Connection, line_id: uuid.UUID, values: dict) -> None:
    connection.execute(update(SupplierInvoiceLine).where(SupplierInvoiceLine.id == line_id).values(**values))


def matched_elsewhere(connection: Connection, po_line_id: uuid.UUID, invoice_id: uuid.UUID) -> Decimal:
    """Quantity of this PO line already matched on the company's other invoices that still count."""
    return connection.execute(
        select(func.coalesce(func.sum(SupplierInvoiceLine.matched_quantity), 0))
        .join(SupplierInvoice, SupplierInvoice.id == SupplierInvoiceLine.invoice_id)
        .where(SupplierInvoiceLine.purchase_order_line_id == po_line_id,
               SupplierInvoiceLine.invoice_id != invoice_id,
               SupplierInvoice.status.not_in(NOT_COUNTED))
    ).scalar_one()


def open_invoice_ids_for_order(connection: Connection, po_id: uuid.UUID) -> list[uuid.UUID]:
    return list(connection.execute(
        select(SupplierInvoice.id).where(SupplierInvoice.purchase_order_id == po_id,
                                         SupplierInvoice.status.in_(("received", "matched", "exception")))
        .order_by(SupplierInvoice.created_at)
    ).scalars())
