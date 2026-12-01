"""Business rules of the disputes module.

    buyer raises ──▶ open ──seller proposes a credit──▶ proposed ──buyer accepts──▶ resolved
                                                         proposed ──buyer declines──▶ open
    buyer withdraws (open or proposed) ──▶ withdrawn
    either side escalates ──▶ same status, but only owners and admins may act from then on

A dispute is settled only when a person on each side has agreed: the seller proposes, the buyer accepts.
Accepting a credit writes a credit note on the seller's invoice (sales) and lowers what the buyer owes on its
copy (payables), each with its own company as the context.

Who may act: on the buyer's side AP, owner or admin; on the seller's side AR, owner or admin. A credit above the
seller's AR credit-note limit (role setting ar / credit_note_limit, default 500) needs a seller owner or admin.
"""

import uuid
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.modules.companies.public import role_setting
from app.modules.disputes import repositories
from app.modules.disputes.schemas import (
    DisputeIn,
    DisputeOut,
    DisputeSummary,
    EventOut,
    MessageIn,
    OptionalMessageIn,
    ProposalIn,
)
from app.modules.payables.public import apply_credit, get_invoice_for_dispute
from app.modules.sales.public import apply_credit_note
from app.shared.auth import CompanyContext

BUYER_ROLES = ("ap", "owner", "admin")
SELLER_ROLES = ("ar", "owner", "admin")
OWNER_ROLES = ("owner", "admin")
DEFAULT_CREDIT_NOTE_LIMIT = Decimal("500")
IN_PROGRESS = ("open", "proposed")


# Reading -------------------------------------------------------------------

def _side(company: CompanyContext, dispute) -> str:
    return "buyer" if dispute.buyer_company_id == company.company_id else "seller"


def _summary(company: CompanyContext, dispute) -> dict:
    buyer = _side(company, dispute) == "buyer"
    return {
        **dispute._mapping,
        "side": "buyer" if buyer else "seller",
        "other_company": dispute.seller_name if buyer else dispute.buyer_name,
        "invoice_number": dispute.supplier_invoice_number if buyer else dispute.customer_invoice_number,
        "invoice_id": dispute.supplier_invoice_id if buyer else dispute.customer_invoice_id,
    }


def credit_note_limit(company: CompanyContext, seller_company_id: uuid.UUID) -> Decimal:
    value = role_setting(company.connection, seller_company_id, "ar", "credit_note_limit")
    return Decimal(str(value["amount"])) if value and "amount" in value else DEFAULT_CREDIT_NOTE_LIMIT


def list_disputes(company: CompanyContext, status_filter: str | None, search: str | None) -> list[DisputeSummary]:
    return [DisputeSummary.model_validate(_summary(company, row))
            for row in repositories.list_disputes(company.connection, status_filter, search)]


def get_dispute(company: CompanyContext, dispute_id: uuid.UUID) -> DisputeOut:
    dispute = repositories.get_dispute(company.connection, dispute_id)
    if dispute is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dispute not found")
    events = [EventOut.model_validate({**event._mapping,
                                       "side": "buyer" if event.company_id == dispute.buyer_company_id else "seller"})
              for event in repositories.get_events(company.connection, dispute_id)]
    waiting = {"open": "seller", "proposed": "buyer"}.get(dispute.status)
    # The seller's limit is read only when the seller asks (role settings are private to each company).
    limit = credit_note_limit(company, dispute.seller_company_id) if _side(company, dispute) == "seller" \
        else DEFAULT_CREDIT_NOTE_LIMIT
    return DisputeOut.model_validate({**_summary(company, dispute), "events": events, "waiting_for": waiting,
                                      "credit_note_limit": limit})


# Raising -------------------------------------------------------------------

def raise_dispute(company: CompanyContext, data: DisputeIn) -> DisputeOut:
    company.require_role(*BUYER_ROLES)
    invoice = get_invoice_for_dispute(company.connection, data.supplier_invoice_id)
    if invoice is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Supplier invoice not found")
    if invoice.seller_company_id is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"{invoice.supplier_name} is not connected: settle it with them directly")
    if invoice.status not in ("matched", "exception"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {invoice.status} invoice cannot be disputed")
    if data.claimed_amount > invoice.invoice_total:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The claim cannot be more than the invoice total")

    savepoint = company.connection.begin_nested()
    try:
        dispute = repositories.create_dispute(company.connection, {
            "number": repositories.next_number(company.connection),
            "buyer_company_id": company.company_id,
            "seller_company_id": invoice.seller_company_id,
            "buyer_name": company.name,
            "seller_name": invoice.supplier_name,
            "supplier_invoice_id": invoice.id,
            "supplier_invoice_number": invoice.number,
            "customer_invoice_id": invoice.seller_invoice_id,
            "customer_invoice_number": invoice.supplier_invoice_number,
            "purchase_order_number": invoice.purchase_order_number,
            "currency": invoice.currency,
            "invoice_total": invoice.invoice_total,
            "reason": data.reason,
            "description": data.description.strip(),
            "claimed_amount": data.claimed_amount,
            "raised_by": company.principal.user_id,
        })
        savepoint.commit()
    except IntegrityError as error:
        savepoint.rollback()
        if "uq_disputes_one_active" in str(error):
            raise HTTPException(status.HTTP_409_CONFLICT, "A dispute about this invoice is already in progress") from None
        raise
    _event(company, dispute.id, "raised", amount=data.claimed_amount, message=data.description.strip())
    return get_dispute(company, dispute.id)


# Moving it forward ---------------------------------------------------------

def propose(company: CompanyContext, dispute_id: uuid.UUID, data: ProposalIn) -> DisputeOut:
    """The seller offers a credit (0 means no credit) with an explanation."""
    dispute = _for_action(company, dispute_id, side="seller", allowed=("open",), action="answered")
    if data.credit > dispute.invoice_total:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The credit cannot be more than the invoice total")
    limit = credit_note_limit(company, company.company_id)
    if data.credit > limit and not company.has_role(*OWNER_ROLES):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            f"Above your credit-note limit of {limit:,.2f}: an owner or admin must propose it")
    repositories.update_dispute(company.connection, dispute_id, {"status": "proposed", "proposed_credit": data.credit})
    _event(company, dispute_id, "proposal", amount=data.credit, message=data.message.strip())
    return get_dispute(company, dispute_id)


def accept(company: CompanyContext, dispute_id: uuid.UUID, data: OptionalMessageIn) -> DisputeOut:
    """The buyer agrees: the dispute is resolved and the credit is written on both invoices."""
    dispute = _for_action(company, dispute_id, side="buyer", allowed=("proposed",), action="accepted")
    credit = dispute.proposed_credit
    repositories.update_dispute(company.connection, dispute_id, {
        "status": "resolved", "agreed_credit": credit, "resolved_at": func.now(),
    })
    _event(company, dispute_id, "accepted", amount=credit, message=(data.message or "").strip() or None)
    if credit > 0:
        apply_credit(company.connection, dispute.buyer_company_id, dispute.supplier_invoice_id, credit)
        apply_credit_note(company.connection, dispute.seller_company_id, dispute.customer_invoice_id, credit)
    return get_dispute(company, dispute_id)


def decline(company: CompanyContext, dispute_id: uuid.UUID, data: MessageIn) -> DisputeOut:
    _for_action(company, dispute_id, side="buyer", allowed=("proposed",), action="declined")
    repositories.update_dispute(company.connection, dispute_id, {"status": "open", "proposed_credit": None})
    _event(company, dispute_id, "declined", message=data.message.strip())
    return get_dispute(company, dispute_id)


def withdraw(company: CompanyContext, dispute_id: uuid.UUID, data: OptionalMessageIn) -> DisputeOut:
    _for_action(company, dispute_id, side="buyer", allowed=IN_PROGRESS, action="withdrawn")
    repositories.update_dispute(company.connection, dispute_id, {"status": "withdrawn", "resolved_at": func.now()})
    _event(company, dispute_id, "withdrawn", message=(data.message or "").strip() or None)
    return get_dispute(company, dispute_id)


def escalate(company: CompanyContext, dispute_id: uuid.UUID, data: OptionalMessageIn) -> DisputeOut:
    """Hand the dispute to the owners: from now on only owners and admins on either side may act."""
    dispute = _for_action(company, dispute_id, side=None, allowed=IN_PROGRESS, action="escalated")
    if dispute.escalated:
        raise HTTPException(status.HTTP_409_CONFLICT, "This dispute is already with the owners")
    repositories.update_dispute(company.connection, dispute_id, {"escalated": True})
    _event(company, dispute_id, "escalated", message=(data.message or "").strip() or None)
    return get_dispute(company, dispute_id)


def comment(company: CompanyContext, dispute_id: uuid.UUID, data: MessageIn) -> DisputeOut:
    _for_action(company, dispute_id, side=None, allowed=IN_PROGRESS, action="commented on", owners_only=False)
    repositories.update_dispute(company.connection, dispute_id, {})
    _event(company, dispute_id, "comment", message=data.message.strip())
    return get_dispute(company, dispute_id)


# Helpers -------------------------------------------------------------------

def _for_action(company: CompanyContext, dispute_id: uuid.UUID, *, side: str | None, allowed: tuple[str, ...],
                action: str, owners_only: bool | None = None):
    """Load and lock the dispute and check the person may act on it now."""
    dispute = repositories.get_dispute(company.connection, dispute_id, lock=True)
    if dispute is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dispute not found")
    my_side = _side(company, dispute)
    company.require_role(*(BUYER_ROLES if my_side == "buyer" else SELLER_ROLES))
    if side is not None and my_side != side:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Only the {side} can do this")
    if dispute.status not in allowed:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {dispute.status} dispute cannot be {action}")
    escalated_rule = dispute.escalated if owners_only is None else owners_only
    if escalated_rule and not company.has_role(*OWNER_ROLES):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This dispute was escalated: only an owner or admin can act")
    return dispute


def _event(company: CompanyContext, dispute_id: uuid.UUID, kind: str, *, amount: Decimal | None = None,
           message: str | None = None) -> None:
    repositories.add_event(company.connection, {
        "dispute_id": dispute_id, "company_id": company.company_id, "user_id": company.principal.user_id,
        "user_name": company.principal.name or company.principal.username, "kind": kind, "amount": amount,
        "message": message,
    })
