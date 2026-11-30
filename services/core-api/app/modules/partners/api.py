"""Endpoints of the partners module. All of them pass the four company checks (company_context)."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, status

from app.modules.partners import connections, services
from app.modules.partners.schemas import (
    CompanyCardOut,
    ConnectionAccept,
    ConnectionCreate,
    ConnectionOut,
    PartnerCreate,
    PartnerOut,
    PartnerUpdate,
)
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


# Connections between SupplySense companies -----------------------------------

connections_router = APIRouter(prefix="/companies/{company_alias}", tags=["connections"])


@connections_router.get("/directory/{alias}", response_model=CompanyCardOut)
def find_company(alias: str, company: CompanyContext = Depends(company_context)):
    """Look up another company by its SupplySense ID. Returns only its name."""
    return connections.find_company(company, alias)


@connections_router.get("/connections", response_model=list[ConnectionOut])
def list_connections(company: CompanyContext = Depends(company_context)):
    """Requests this company sent (outgoing) and received (incoming), newest first."""
    return connections.list_connections(company)


@connections_router.post("/connections", response_model=ConnectionOut, status_code=status.HTTP_201_CREATED)
def send_request(data: ConnectionCreate, company: CompanyContext = Depends(company_context)):
    """Ask another company to connect (owner or admin)."""
    return connections.send_request(company, data)


@connections_router.post("/connections/{request_id}/accept", response_model=ConnectionOut)
def accept_request(request_id: uuid.UUID, data: ConnectionAccept | None = None,
                   company: CompanyContext = Depends(company_context)):
    """Accept a request this company received (owner or admin). Both companies become connected."""
    return connections.accept_request(company, request_id, data or ConnectionAccept())


@connections_router.post("/connections/{request_id}/decline", response_model=ConnectionOut)
def decline_request(request_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return connections.decline_request(company, request_id)


@connections_router.post("/connections/{request_id}/cancel", response_model=ConnectionOut)
def cancel_request(request_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    """Withdraw a request this company sent (owner or admin)."""
    return connections.cancel_request(company, request_id)
