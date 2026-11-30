"""Business rules of the purchasing module.

How a purchase order moves:
    draft ──submit──▶ approved                       (total within the approval limit, or owner/admin)
    draft ──submit──▶ pending_approval ──approve──▶ approved
                                        └─reject──▶ draft
    approved ──send──▶ sent ──(goods receipts)──▶ partially_received ──▶ received
    any status before anything is received ──cancel──▶ cancelled
"""

import uuid
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func

from app.modules.companies.public import role_setting
from app.modules.partners.public import get_partner
from app.modules.purchasing import repositories
from app.modules.purchasing.schemas import LineOut, PurchaseOrderIn, PurchaseOrderOut, PurchaseOrderSummary
from app.shared.auth import CompanyContext

CREATE_ROLES = ("buyer", "owner", "admin")     # who can create, edit, submit, send and cancel
APPROVE_ROLES = ("owner", "admin")              # who can approve, and who never needs approval
DEFAULT_APPROVAL_LIMIT = Decimal("1000")        # changeable per company: role setting buyer / po_approval_limit


def approval_limit(company: CompanyContext) -> Decimal:
    value = role_setting(company.connection, company.company_id, "buyer", "po_approval_limit")
    return Decimal(str(value["amount"])) if value and "amount" in value else DEFAULT_APPROVAL_LIMIT


# Reading -----------------------------------------------------------------

def list_orders(company: CompanyContext, status_filter: str | None, search: str | None) -> list[PurchaseOrderSummary]:
    rows = repositories.list_orders(company.connection, status_filter, search)
    return [PurchaseOrderSummary.model_validate(row) for row in rows]


def get_order(company: CompanyContext, po_id: uuid.UUID) -> PurchaseOrderOut:
    order = repositories.get_order(company.connection, po_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Purchase order not found")
    lines = [LineOut.model_validate(line) for line in repositories.get_lines(company.connection, po_id)]
    return PurchaseOrderOut.model_validate({**order._mapping, "lines": lines, "approval_limit": approval_limit(company)})


# Creating and editing a draft --------------------------------------------

def _supplier(company: CompanyContext, partner_id: uuid.UUID):
    partner = get_partner(company.connection, partner_id)
    if partner is None or not partner.active:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose an active partner")
    if not partner.is_supplier:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{partner.name} is not one of your suppliers")
    return partner


def create_order(company: CompanyContext, data: PurchaseOrderIn) -> PurchaseOrderOut:
    company.require_role(*CREATE_ROLES)
    supplier = _supplier(company, data.partner_id)
    order = repositories.create_order(company.connection, {
        "company_id": company.company_id,
        "number": repositories.next_number(company.connection, "PO"),
        "partner_id": supplier.id,
        "supplier_name": supplier.name,
        "currency": supplier.currency,
        "expected_date": data.expected_date,
        "notes": data.notes,
        "created_by": company.principal.user_id,
    })
    repositories.replace_lines(company.connection, company.company_id, order.id,
                               [line.model_dump() for line in data.lines])
    return get_order(company, order.id)


def update_order(company: CompanyContext, po_id: uuid.UUID, data: PurchaseOrderIn) -> PurchaseOrderOut:
    company.require_role(*CREATE_ROLES)
    order = _locked(company, po_id, allowed=("draft",), action="edited")
    supplier = _supplier(company, data.partner_id)
    repositories.update_order(company.connection, order.id, {
        "partner_id": supplier.id, "supplier_name": supplier.name, "currency": supplier.currency,
        "expected_date": data.expected_date, "notes": data.notes,
    })
    repositories.replace_lines(company.connection, company.company_id, order.id,
                               [line.model_dump() for line in data.lines])
    return get_order(company, order.id)


# Moving through the steps -------------------------------------------------

def submit_order(company: CompanyContext, po_id: uuid.UUID) -> PurchaseOrderOut:
    company.require_role(*CREATE_ROLES)
    order = _locked(company, po_id, allowed=("draft",), action="submitted")
    if not repositories.get_lines(company.connection, po_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Add at least one line before submitting")

    total = repositories.total(company.connection, po_id)
    if company.has_role(*APPROVE_ROLES) or total <= approval_limit(company):
        repositories.update_order(company.connection, order.id, {
            "status": "approved", "approved_by": company.principal.user_id, "approved_at": func.now(),
        })
    else:
        repositories.update_order(company.connection, order.id, {"status": "pending_approval"})
    return get_order(company, po_id)


def approve_order(company: CompanyContext, po_id: uuid.UUID) -> PurchaseOrderOut:
    company.require_role(*APPROVE_ROLES)
    _locked(company, po_id, allowed=("pending_approval",), action="approved")
    repositories.update_order(company.connection, po_id, {
        "status": "approved", "approved_by": company.principal.user_id, "approved_at": func.now(),
    })
    return get_order(company, po_id)


def reject_order(company: CompanyContext, po_id: uuid.UUID) -> PurchaseOrderOut:
    """Sends it back to draft so the buyer can change it."""
    company.require_role(*APPROVE_ROLES)
    _locked(company, po_id, allowed=("pending_approval",), action="rejected")
    repositories.update_order(company.connection, po_id, {"status": "draft"})
    return get_order(company, po_id)


def send_order(company: CompanyContext, po_id: uuid.UUID) -> PurchaseOrderOut:
    company.require_role(*CREATE_ROLES)
    _locked(company, po_id, allowed=("approved",), action="sent")
    repositories.update_order(company.connection, po_id, {"status": "sent", "sent_at": func.now()})
    return get_order(company, po_id)


def cancel_order(company: CompanyContext, po_id: uuid.UUID) -> PurchaseOrderOut:
    company.require_role(*CREATE_ROLES)
    _locked(company, po_id, allowed=("draft", "pending_approval", "approved", "sent"), action="cancelled")
    if any(line.received_quantity > 0 for line in repositories.get_lines(company.connection, po_id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Goods have already been received for this purchase order")
    repositories.update_order(company.connection, po_id, {"status": "cancelled", "cancelled_at": func.now()})
    return get_order(company, po_id)


def _locked(company: CompanyContext, po_id: uuid.UUID, *, allowed: tuple[str, ...], action: str):
    order = repositories.get_order(company.connection, po_id, lock=True)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Purchase order not found")
    if order.status not in allowed:
        readable = order.status.replace("_", " ")
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {readable} purchase order cannot be {action}")
    return order
