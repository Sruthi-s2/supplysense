"""Database access for the sales module. Row-level security limits every query to the current company."""

import uuid

from sqlalchemy import Connection, func, insert, or_, select, text, update

from app.modules.sales.models import CustomerInvoice, CustomerInvoiceLine, SalesOrder, SalesOrderLine

SO = SalesOrder.__table__.c
SO_LINE = SalesOrderLine.__table__.c
INVOICE = CustomerInvoice.__table__.c
INVOICE_LINE = CustomerInvoiceLine.__table__.c


def next_number(connection: Connection, document_type: str) -> str:
    return connection.execute(text("SELECT sales.next_number(:t)"), {"t": document_type}).scalar_one()


def _search(query, columns, search: str | None):
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(or_(*(column.ilike(pattern) for column in columns)))
    return query


# Sales orders --------------------------------------------------------------

def list_orders(connection: Connection, status: str | None, search: str | None):
    query = select(*SO).order_by(SalesOrder.created_at.desc())
    if status:
        query = query.where(SalesOrder.status == status)
    query = _search(query, (SalesOrder.number, SalesOrder.customer_name, SalesOrder.customer_reference), search)
    return connection.execute(query).all()


def get_order(connection: Connection, order_id: uuid.UUID, *, lock: bool = False):
    query = select(*SO).where(SalesOrder.id == order_id)
    if lock:
        query = query.with_for_update()
    return connection.execute(query).first()


def get_order_lines(connection: Connection, order_id: uuid.UUID):
    return connection.execute(
        select(*SO_LINE).where(SalesOrderLine.sales_order_id == order_id).order_by(SalesOrderLine.line_no)
    ).all()


def create_order(connection: Connection, values: dict, lines: list[dict]):
    order = connection.execute(insert(SalesOrder).values(**values).returning(*SO)).one()
    connection.execute(insert(SalesOrderLine), [
        {**line, "company_id": values["company_id"], "sales_order_id": order.id, "line_no": number}
        for number, line in enumerate(lines, start=1)
    ])
    return order


def update_order(connection: Connection, order_id: uuid.UUID, values: dict) -> None:
    connection.execute(update(SalesOrder).where(SalesOrder.id == order_id).values(**values, updated_at=func.now()))


# Customer invoices ---------------------------------------------------------

def list_invoices(connection: Connection, status: str | None, search: str | None,
                  sales_order_id: uuid.UUID | None = None):
    query = select(*INVOICE).order_by(CustomerInvoice.created_at.desc())
    if status:
        query = query.where(CustomerInvoice.status == status)
    if sales_order_id:
        query = query.where(CustomerInvoice.sales_order_id == sales_order_id)
    query = _search(query, (CustomerInvoice.number, CustomerInvoice.customer_name,
                            CustomerInvoice.customer_reference), search)
    return connection.execute(query).all()


def open_invoice_for(connection: Connection, order_id: uuid.UUID):
    """The order's draft or issued invoice, if any (an order is billed once)."""
    return connection.execute(
        select(*INVOICE).where(CustomerInvoice.sales_order_id == order_id, CustomerInvoice.status != "cancelled")
    ).first()


def get_invoice(connection: Connection, invoice_id: uuid.UUID, *, lock: bool = False):
    query = select(*INVOICE).where(CustomerInvoice.id == invoice_id)
    if lock:
        query = query.with_for_update()
    return connection.execute(query).first()


def get_invoice_lines(connection: Connection, invoice_id: uuid.UUID):
    return connection.execute(
        select(*INVOICE_LINE).where(CustomerInvoiceLine.invoice_id == invoice_id).order_by(CustomerInvoiceLine.line_no)
    ).all()


def create_invoice(connection: Connection, values: dict, lines: list[dict]):
    invoice = connection.execute(insert(CustomerInvoice).values(**values).returning(*INVOICE)).one()
    connection.execute(insert(CustomerInvoiceLine), [
        {**line, "company_id": values["company_id"], "invoice_id": invoice.id, "line_no": number}
        for number, line in enumerate(lines, start=1)
    ])  # a trigger sets the invoice total
    return invoice


def update_invoice(connection: Connection, invoice_id: uuid.UUID, values: dict) -> None:
    connection.execute(
        update(CustomerInvoice).where(CustomerInvoice.id == invoice_id).values(**values, updated_at=func.now())
    )
