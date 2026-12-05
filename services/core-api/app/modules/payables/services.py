"""Business rules of the payables module (accounts payable).

How a supplier invoice moves:
    (arrives from a connected supplier, or typed in by AP) received ──match──▶ matched | exception
    matched or exception ──approve──▶ approved ──pay──▶ paid
    received, matched or exception ──reject──▶ rejected
    (the connected supplier withdraws it) ──▶ cancelled

Approving never changes what will be paid: the payable total from the match (only what was received, at the
agreed price) is what gets paid, even for an exception, and never more than the bill after a credit agreed in a
dispute. While a dispute about the invoice is in progress it cannot be approved or paid. Above the AP payment approval limit (role setting
ap / payment_approval_limit, default 1000) only an owner or admin may approve.
"""

import uuid
from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.modules.companies.public import role_setting
from app.modules.disputes.public import latest_dispute_for_supplier_invoice
from app.modules.partners.public import get_partner
from app.modules.payables import repositories
from app.modules.payables.matching import OPEN_FOR_MATCHING, amount_to_pay, rematch, tolerance_percent
from app.modules.payables.schemas import (
    InvoiceLineOut,
    RejectIn,
    SupplierInvoiceIn,
    SupplierInvoiceOut,
    SupplierInvoiceSummary,
)
from app.modules.purchasing.public import get_order_for_matching
from app.modules.sales.public import mark_invoice_paid
from app.shared.auth import CompanyContext

AP_ROLES = ("ap", "owner", "admin")
UNLIMITED_ROLES = ("owner", "admin")
DEFAULT_PAYMENT_LIMIT = Decimal("1000")


def payment_limit(company: CompanyContext) -> Decimal:
    value = role_setting(company.connection, company.company_id, "ap", "payment_approval_limit")
    return Decimal(str(value["amount"])) if value and "amount" in value else DEFAULT_PAYMENT_LIMIT


def _summary(row) -> dict:
    return {**row._mapping, "connected": row.source_invoice_id is not None, "amount_to_pay": amount_to_pay(row)}


# Reading -------------------------------------------------------------------

def list_invoices(company: CompanyContext, status_filter: str | None, search: str | None) -> list[SupplierInvoiceSummary]:
    return [SupplierInvoiceSummary.model_validate(_summary(row))
            for row in repositories.list_invoices(company.connection, status_filter, search)]


def get_invoice(company: CompanyContext, invoice_id: uuid.UUID) -> SupplierInvoiceOut:
    invoice = repositories.get_invoice(company.connection, invoice_id)
    if invoice is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Supplier invoice not found")
    lines = [InvoiceLineOut.model_validate(line) for line in repositories.get_lines(company.connection, invoice_id)]
    return SupplierInvoiceOut.model_validate({
        **_summary(invoice), "lines": lines,
        "dispute": latest_dispute_for_supplier_invoice(company.connection, invoice_id),
        "price_tolerance_percent": tolerance_percent(company.connection, company.company_id),
        "payment_approval_limit": payment_limit(company),
    })


# Typing in an invoice from an offline supplier -----------------------------

def create_invoice(company: CompanyContext, data: SupplierInvoiceIn) -> SupplierInvoiceOut:
    company.require_role(*AP_ROLES)
    order = get_order_for_matching(company.connection, data.purchase_order_id)
    if order is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose one of your purchase orders")
    if not order.invoiceable:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{order.number} has not been sent, so it cannot be billed yet")
    supplier = get_partner(company.connection, order.partner_id)
    if supplier is not None and supplier.connected:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"{supplier.name} is connected: their invoices arrive here by themselves")

    lines = []
    for line in data.lines:
        po_line = order.lines.get(line.purchase_order_line_id)
        if po_line is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "An invoice line is not on this purchase order")
        lines.append({"purchase_order_line_id": po_line.id, "description": po_line.description,
                      "quantity": line.quantity, "unit": po_line.unit, "unit_price": line.unit_price})

    terms = supplier.payment_terms_days if supplier else 30
    savepoint = company.connection.begin_nested()
    try:
        invoice = repositories.create_invoice(company.connection, {
            "company_id": company.company_id,
            "number": repositories.next_number(company.connection),
            "supplier_invoice_number": data.supplier_invoice_number.strip(),
            "partner_id": order.partner_id,
            "supplier_name": order.supplier_name,
            "purchase_order_id": order.id,
            "purchase_order_number": order.number,
            "currency": order.currency,
            "invoice_date": data.invoice_date,
            "due_date": data.due_date or data.invoice_date + timedelta(days=terms),
            "notes": data.notes,
            "channel": data.channel,
            "created_by": company.principal.user_id,
        }, lines)
        savepoint.commit()
    except IntegrityError as error:
        savepoint.rollback()
        if "uq_supplier_invoices_supplier_number" in str(error):
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"Invoice {data.supplier_invoice_number} from {order.supplier_name} is already recorded") from None
        if "due_after_invoice" in str(error):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The due date cannot be before the invoice date") from None
        raise
    rematch(company.connection, invoice.id)
    return get_invoice(company, invoice.id)


# Deciding ------------------------------------------------------------------

def recheck(company: CompanyContext, invoice_id: uuid.UUID) -> SupplierInvoiceOut:
    company.require_role(*AP_ROLES)
    _locked(company, invoice_id, allowed=OPEN_FOR_MATCHING, action="matched again")
    rematch(company.connection, invoice_id)
    return get_invoice(company, invoice_id)


def approve(company: CompanyContext, invoice_id: uuid.UUID) -> SupplierInvoiceOut:
    company.require_role(*AP_ROLES)
    invoice = _locked(company, invoice_id, allowed=("matched", "exception"), action="approved")
    _no_dispute_in_progress(company, invoice_id)
    to_pay = amount_to_pay(invoice)
    if to_pay <= 0:
        raise HTTPException(status.HTTP_409_CONFLICT, "Nothing is payable yet: no billed goods have been received")
    limit = payment_limit(company)
    if to_pay > limit and not company.has_role(*UNLIMITED_ROLES):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            f"Above your payment approval limit of {limit:,.2f}: an owner or admin must approve")
    repositories.update_invoice(company.connection, invoice_id, {
        "status": "approved", "approved_by": company.principal.user_id, "approved_at": func.now(),
    })
    return get_invoice(company, invoice_id)


def reject(company: CompanyContext, invoice_id: uuid.UUID, data: RejectIn) -> SupplierInvoiceOut:
    company.require_role(*AP_ROLES)
    _locked(company, invoice_id, allowed=OPEN_FOR_MATCHING, action="rejected")
    repositories.update_invoice(company.connection, invoice_id, {"status": "rejected",
                                                                  "rejection_reason": data.reason.strip()})
    return get_invoice(company, invoice_id)


def pay(company: CompanyContext, invoice_id: uuid.UUID) -> SupplierInvoiceOut:
    """Record the payment of the approved payable total. A connected supplier sees its invoice as paid."""
    company.require_role(*AP_ROLES)
    invoice = _locked(company, invoice_id, allowed=("approved",), action="paid")
    _no_dispute_in_progress(company, invoice_id)
    to_pay = amount_to_pay(invoice)
    repositories.update_invoice(company.connection, invoice_id, {
        "status": "paid", "paid_by": company.principal.user_id, "paid_at": func.now(), "paid_amount": to_pay,
    })
    if invoice.source_invoice_id is not None:
        mark_invoice_paid(company.connection, invoice.source_company_id, invoice.source_invoice_id, to_pay)
    return get_invoice(company, invoice_id)


def _no_dispute_in_progress(company: CompanyContext, invoice_id: uuid.UUID) -> None:
    dispute = latest_dispute_for_supplier_invoice(company.connection, invoice_id)
    if dispute is not None and dispute.status in ("open", "proposed"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Dispute {dispute.number} is in progress: settle it first")


def _locked(company: CompanyContext, invoice_id: uuid.UUID, *, allowed: tuple[str, ...], action: str):
    invoice = repositories.get_invoice(company.connection, invoice_id, lock=True)
    if invoice is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Supplier invoice not found")
    if invoice.status not in allowed:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {invoice.status} invoice cannot be {action}")
    return invoice
