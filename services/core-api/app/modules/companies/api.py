"""Endpoints of the companies module."""

from fastapi import APIRouter, Depends
from sqlalchemy import Connection

from app.modules.companies import services
from app.modules.companies.schemas import MeResponse, MyRolesInCompany
from app.shared.auth import CompanyContext, Principal, company_context, current_principal
from app.shared.db import get_connection

router = APIRouter(tags=["companies"])


@router.get("/me", response_model=MeResponse)
def me(principal: Principal = Depends(current_principal), connection: Connection = Depends(get_connection)):
    """Who I am, and every company I can work in with my roles there."""
    return services.get_me(connection, principal)


@router.get("/companies/{company_alias}/me", response_model=MyRolesInCompany)
def my_roles_in_company(company: CompanyContext = Depends(company_context)):
    """My roles in one company. Passes all four checks (token, company in token, membership, context)."""
    return services.get_my_roles(company)
