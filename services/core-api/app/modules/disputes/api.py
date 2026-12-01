"""Endpoints of the disputes module. All of them pass the four company checks (company_context)."""

import uuid

from fastapi import APIRouter, Body, Depends, Query, status

from app.modules.disputes import services
from app.modules.disputes.schemas import (
    DisputeIn,
    DisputeOut,
    DisputeSummary,
    MessageIn,
    OptionalMessageIn,
    ProposalIn,
    StatusName,
)
from app.shared.auth import CompanyContext, company_context

router = APIRouter(prefix="/companies/{company_alias}/disputes", tags=["disputes"])


@router.get("", response_model=list[DisputeSummary])
def list_disputes(
    status_filter: StatusName | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=100),
    company: CompanyContext = Depends(company_context),
):
    """Disputes this company raised (as buyer) and disputes raised against it (as seller)."""
    return services.list_disputes(company, status_filter, q)


@router.post("", response_model=DisputeOut, status_code=status.HTTP_201_CREATED)
def raise_dispute(data: DisputeIn, company: CompanyContext = Depends(company_context)):
    """Raise a dispute about a supplier invoice from a connected supplier (AP, owner or admin)."""
    return services.raise_dispute(company, data)


@router.get("/{dispute_id}", response_model=DisputeOut)
def get_dispute(dispute_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return services.get_dispute(company, dispute_id)


@router.post("/{dispute_id}/propose", response_model=DisputeOut)
def propose(dispute_id: uuid.UUID, data: ProposalIn, company: CompanyContext = Depends(company_context)):
    """The seller proposes a credit (0 for none)."""
    return services.propose(company, dispute_id, data)


@router.post("/{dispute_id}/accept", response_model=DisputeOut)
def accept(dispute_id: uuid.UUID, data: OptionalMessageIn = Body(default_factory=OptionalMessageIn),
           company: CompanyContext = Depends(company_context)):
    """The buyer accepts the proposal: resolved, and the credit is applied to both invoices."""
    return services.accept(company, dispute_id, data)


@router.post("/{dispute_id}/decline", response_model=DisputeOut)
def decline(dispute_id: uuid.UUID, data: MessageIn, company: CompanyContext = Depends(company_context)):
    return services.decline(company, dispute_id, data)


@router.post("/{dispute_id}/withdraw", response_model=DisputeOut)
def withdraw(dispute_id: uuid.UUID, data: OptionalMessageIn = Body(default_factory=OptionalMessageIn),
             company: CompanyContext = Depends(company_context)):
    return services.withdraw(company, dispute_id, data)


@router.post("/{dispute_id}/escalate", response_model=DisputeOut)
def escalate(dispute_id: uuid.UUID, data: OptionalMessageIn = Body(default_factory=OptionalMessageIn),
             company: CompanyContext = Depends(company_context)):
    """Either side hands it to the owners."""
    return services.escalate(company, dispute_id, data)


@router.post("/{dispute_id}/comments", response_model=DisputeOut)
def comment(dispute_id: uuid.UUID, data: MessageIn, company: CompanyContext = Depends(company_context)):
    return services.comment(company, dispute_id, data)
