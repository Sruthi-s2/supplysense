"""Business rules of the sales module.

How a sales order moves:
    (arrives from a connected customer's PO) new ──accept──▶ accepted
                                             new ──reject──▶ rejected
    (typed in for an offline customer)            accepted
    accepted ──ship──▶ shipped ──invoice issued──▶ invoiced
    new or accepted ──cancel──▶ cancelled

How a customer invoice moves (one per shipped order, all of it):
    draft ──issue──▶ issued ──(connected customer pays)──▶ paid
    draft or issued ──cancel──▶ cancelled   (the order goes back to shipped, so it can be billed again)

For connected customers, every step is also shown on their purchase order (purchasing/public.py), and an
issued invoice arrives in their supplier invoices, matched against what they received (payables/public.py).
Cancelling an issued invoice withdraws their copy too, unless they have already paid it.
Shipping does not record their delivery: the customer still counts what arrives (goods receipt), because
"shipped" is not "received" and the three-way match pays only for what was received.
"""

import uuid
from datetime import date, timedelta

from fastapi import HTTPException, status
from sqlalchemy import func

from app.modules.catalogue.public import change_stock, check_products
from app.modules.collections.public import reminders_for_invoice
from app.modules.disputes.public import latest_dispute_for_customer_invoice
from app.modules.partners.public import get_partner
from app.modules.payables.public import (
    HandoffRefused,
    IncomingInvoice,
    IncomingInvoiceLine,
    receive_customer_invoice,
    withdraw_customer_invoice,
)
from app.modules.purchasing.public import set_supplier_status
from app.modules.sales import repositories
from app.modules.sales.schemas import (
    InvoiceCreateIn,
    InvoiceLineOut,
    InvoiceOut,
    InvoiceSummary,
    OrderLineOut,
    RejectIn,
    SalesOrderIn,
    SalesOrderOut,
    SalesOrderSummary,
)
from app.shared.auth import CompanyContext

ORDER_ROLES = ("sales", "owner", "admin")     # who can create, accept, reject, ship and cancel orders
INVOICE_ROLES = ("ar", "owner", "admin")      # who can create, issue and cancel invoices
DEFAULT_PAYMENT_TERMS_DAYS = 30


# Reading -------------------------------------------------------------------

def _order_summary(row) -> dict:
    return {**row._mapping, "connected": row.source_purchase_order_id is not None}


def list_orders(company: CompanyContext, status_filter: str | None, search: str | None) -> list[SalesOrderSummary]:
    return [SalesOrderSummary.model_validate(_order_summary(row))
            for row in repositories.list_orders(company.connection, status_filter, search)]


def get_order(company: CompanyContext, order_id: uuid.UUID) -> SalesOrderOut:
    order = repositories.get_order(company.connection, order_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sales order not found")
    lines = [OrderLineOut.model_validate(line) for line in repositories.get_order_lines(company.connection, order_id)]
    invoices = [InvoiceSummary.model_validate(row)
                for row in repositories.list_invoices(company.connection, None, None, sales_order_id=order_id)]
    return SalesOrderOut.model_validate({**_order_summary(order), "lines": lines, "invoices": invoices})


def list_invoices(company: CompanyContext, status_filter: str | None, search: str | None) -> list[InvoiceSummary]:
    return [InvoiceSummary.model_validate(row)
            for row in repositories.list_invoices(company.connection, status_filter, search)]


def get_invoice(company: CompanyContext, invoice_id: uuid.UUID) -> InvoiceOut:
    invoice = repositories.get_invoice(company.connection, invoice_id)
    if invoice is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    order = repositories.get_order(company.connection, invoice.sales_order_id)
    lines = [InvoiceLineOut.model_validate(line)
             for line in repositories.get_invoice_lines(company.connection, invoice_id)]
    return InvoiceOut.model_validate({
        **invoice._mapping, "sales_order_number": order.number, "lines": lines,
        "connected": order.source_purchase_order_id is not None,
        "dispute": latest_dispute_for_customer_invoice(company.connection, invoice_id),
        "reminders": reminders_for_invoice(company.connection, invoice_id),
    })


# Sales orders --------------------------------------------------------------

def create_order(company: CompanyContext, data: SalesOrderIn) -> SalesOrderOut:
    """A manual order for an offline customer: the sales team agreed it already, so it starts accepted."""
    company.require_role(*ORDER_ROLES)
    customer = get_partner(company.connection, data.partner_id)
    if customer is None or not customer.active:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose an active partner")
    if not customer.is_customer:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{customer.name} is not one of your customers")
    if customer.connected:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"{customer.name} is connected: their purchase orders arrive here by themselves")
    try:
        check_products(company.connection, {line.product_id for line in data.lines if line.product_id})
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
    order = repositories.create_order(company.connection, {
        "company_id": company.company_id,
        "number": repositories.next_number(company.connection, "SO"),
        "partner_id": customer.id,
        "customer_name": customer.name,
        "customer_reference": data.customer_reference,
        "status": "accepted",
        "channel": data.channel,
        "currency": customer.currency,
        "requested_date": data.requested_date,
        "notes": data.notes,
        "created_by": company.principal.user_id,
        "decided_by": company.principal.user_id,
        "decided_at": func.now(),
    }, [line.model_dump() for line in data.lines])
    return get_order(company, order.id)


def accept_order(company: CompanyContext, order_id: uuid.UUID) -> SalesOrderOut:
    company.require_role(*ORDER_ROLES)
    order = _locked_order(company, order_id, allowed=("new",), action="accepted")
    repositories.update_order(company.connection, order_id, {
        "status": "accepted", "decided_by": company.principal.user_id, "decided_at": func.now(),
    })
    _tell_customer(company, order, "accepted")
    return get_order(company, order_id)


def reject_order(company: CompanyContext, order_id: uuid.UUID, data: RejectIn) -> SalesOrderOut:
    company.require_role(*ORDER_ROLES)
    order = _locked_order(company, order_id, allowed=("new",), action="rejected")
    repositories.update_order(company.connection, order_id, {
        "status": "rejected", "rejection_reason": data.reason.strip(),
        "decided_by": company.principal.user_id, "decided_at": func.now(),
    })
    _tell_customer(company, order, "rejected")
    return get_order(company, order_id)


def ship_order(company: CompanyContext, order_id: uuid.UUID) -> SalesOrderOut:
    """The whole order leaves the warehouse."""
    company.require_role(*ORDER_ROLES)
    order = _locked_order(company, order_id, allowed=("accepted",), action="shipped")
    repositories.update_order(company.connection, order_id, {"status": "shipped", "shipped_at": func.now()})
    stock = {}
    for line in repositories.get_order_lines(company.connection, order_id):  # it leaves the shelf
        if line.product_id:
            stock[line.product_id] = stock.get(line.product_id, 0) - line.quantity
    change_stock(company.connection, stock)
    _tell_customer(company, order, "shipped")
    return get_order(company, order_id)


def cancel_order(company: CompanyContext, order_id: uuid.UUID) -> SalesOrderOut:
    company.require_role(*ORDER_ROLES)
    order = _locked_order(company, order_id, allowed=("new", "accepted"), action="cancelled")
    repositories.update_order(company.connection, order_id, {"status": "cancelled", "cancelled_at": func.now()})
    _tell_customer(company, order, "cancelled")
    return get_order(company, order_id)


# Customer invoices ---------------------------------------------------------

def create_invoice(company: CompanyContext, order_id: uuid.UUID, data: InvoiceCreateIn) -> InvoiceOut:
    """A draft invoice for everything on a shipped order."""
    company.require_role(*INVOICE_ROLES)
    order = _locked_order(company, order_id, allowed=("shipped",), action="invoiced")
    if repositories.open_invoice_for(company.connection, order_id) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This order already has an invoice")

    customer = get_partner(company.connection, order.partner_id)
    terms = customer.payment_terms_days if customer else DEFAULT_PAYMENT_TERMS_DAYS
    invoice_date = data.invoice_date or date.today()
    lines = repositories.get_order_lines(company.connection, order_id)
    invoice = repositories.create_invoice(company.connection, {
        "company_id": company.company_id,
        "number": repositories.next_number(company.connection, "INV"),
        "sales_order_id": order_id,
        "partner_id": order.partner_id,
        "customer_name": order.customer_name,
        "customer_reference": order.customer_reference,
        "currency": order.currency,
        "invoice_date": invoice_date,
        "due_date": invoice_date + timedelta(days=terms),
        "notes": data.notes,
        "created_by": company.principal.user_id,
    }, [{"sales_order_line_id": line.id, "description": line.description, "quantity": line.quantity,
         "unit": line.unit, "unit_price": line.unit_price} for line in lines])
    return get_invoice(company, invoice.id)


def issue_invoice(company: CompanyContext, invoice_id: uuid.UUID) -> InvoiceOut:
    company.require_role(*INVOICE_ROLES)
    invoice = _locked_invoice(company, invoice_id, allowed=("draft",), action="issued")
    repositories.update_invoice(company.connection, invoice_id, {
        "status": "issued", "issued_by": company.principal.user_id, "issued_at": func.now(),
    })
    order = repositories.get_order(company.connection, invoice.sales_order_id, lock=True)
    repositories.update_order(company.connection, order.id, {"status": "invoiced"})
    _tell_customer(company, order, "invoiced")
    if order.source_purchase_order_id is not None:  # deliver it into the customer's supplier invoices
        _send_to_customer(company, invoice, order)
    return get_invoice(company, invoice_id)


def _send_to_customer(company: CompanyContext, invoice, order) -> None:
    order_lines = {line.id: line for line in repositories.get_order_lines(company.connection, order.id)}
    lines = tuple(
        IncomingInvoiceLine(
            purchase_order_line_id=order_lines[line.sales_order_line_id].source_line_id
            if line.sales_order_line_id in order_lines else None,
            description=line.description, quantity=line.quantity, unit=line.unit, unit_price=line.unit_price,
        )
        for line in repositories.get_invoice_lines(company.connection, invoice.id)
    )
    try:
        receive_customer_invoice(company.connection, order.source_company_id, IncomingInvoice(
            invoice_id=invoice.id, number=invoice.number, seller_company_id=company.company_id,
            purchase_order_id=order.source_purchase_order_id, currency=invoice.currency,
            invoice_date=invoice.invoice_date, due_date=invoice.due_date, notes=invoice.notes, lines=lines,
        ))
    except HandoffRefused as refused:
        raise HTTPException(status.HTTP_409_CONFLICT, str(refused)) from None


def cancel_invoice(company: CompanyContext, invoice_id: uuid.UUID) -> InvoiceOut:
    company.require_role(*INVOICE_ROLES)
    invoice = _locked_invoice(company, invoice_id, allowed=("draft", "issued"), action="cancelled")
    dispute = latest_dispute_for_customer_invoice(company.connection, invoice_id)
    if dispute is not None and dispute.status in ("open", "proposed"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Dispute {dispute.number} is in progress: settle it first")
    order = repositories.get_order(company.connection, invoice.sales_order_id, lock=True)
    if invoice.status == "issued" and order.source_company_id is not None and \
            not withdraw_customer_invoice(company.connection, order.source_company_id, invoice_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "The customer has already paid this invoice")
    repositories.update_invoice(company.connection, invoice_id, {"status": "cancelled", "cancelled_at": func.now()})
    if invoice.status == "issued":  # the order is no longer billed
        repositories.update_order(company.connection, order.id, {"status": "shipped"})
        _tell_customer(company, order, "shipped")
    return get_invoice(company, invoice_id)


# Helpers -------------------------------------------------------------------

def _tell_customer(company: CompanyContext, order, new_status: str) -> None:
    """Show a connected customer the new status on their purchase order."""
    if order.source_purchase_order_id is not None:
        set_supplier_status(company.connection, order.source_company_id, order.source_purchase_order_id, new_status)


def _locked_order(company: CompanyContext, order_id: uuid.UUID, *, allowed: tuple[str, ...], action: str):
    order = repositories.get_order(company.connection, order_id, lock=True)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sales order not found")
    if order.status not in allowed:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {order.status} sales order cannot be {action}")
    return order


def _locked_invoice(company: CompanyContext, invoice_id: uuid.UUID, *, allowed: tuple[str, ...], action: str):
    invoice = repositories.get_invoice(company.connection, invoice_id, lock=True)
    if invoice is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    if invoice.status not in allowed:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {invoice.status} invoice cannot be {action}")
    return invoice
