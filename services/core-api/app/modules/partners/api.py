"""Endpoints of the partners module. All of them pass the four company checks (company_context)."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, status

from app.modules.partners import services
from app.modules.partners.schemas import PartnerCreate, PartnerOut, PartnerUpdate
from app.shared.auth import CompanyContext, company_context

router = APIRouter(prefix="/companies/{company_alias}/partners", tags=["partners"])


@router.get("", response_model=list[PartnerOut])
def list_partners(
    kind: Literal["customer", "supplier"] | None = None,
    q: str | None = Query(default=None, max_length=100, description="Search in name and email"),
    include_archived: bool = False,
    company: CompanyContext = Depends(company_context),
):
    """The company's partners, by name. Filter by customers or suppliers, or search."""
    return services.list_partners(company, kind, q, include_archived)


@router.post("", response_model=PartnerOut, status_code=status.HTTP_201_CREATED)
def create_partner(data: PartnerCreate, company: CompanyContext = Depends(company_context)):
    """Add an offline partner (owner or admin)."""
    return services.create_partner(company, data)


@router.get("/{partner_id}", response_model=PartnerOut)
def get_partner(partner_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return services.get_partner(company, partner_id)


@router.patch("/{partner_id}", response_model=PartnerOut)
def update_partner(partner_id: uuid.UUID, data: PartnerUpdate, company: CompanyContext = Depends(company_context)):
    """Change a partner's details, or archive it with {"status": "archived"} (owner or admin)."""
    return services.update_partner(company, partner_id, data)
