"""Endpoints of the companies module."""

from fastapi import APIRouter, Depends
from sqlalchemy import Connection

from app.modules.companies import services
from app.modules.companies.schemas import CloudOptIn, CompanyAiSettings, MeResponse, MyRolesInCompany, PlatformAiSettings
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


@router.get("/platform/ai-settings", response_model=PlatformAiSettings)
def platform_ai(principal: Principal = Depends(current_principal), connection: Connection = Depends(get_connection)):
    """Platform admin: is a cloud AI model available to companies?"""
    return services.get_platform_ai(connection, principal)


@router.put("/platform/ai-settings", response_model=PlatformAiSettings)
def set_platform_ai(data: PlatformAiSettings, principal: Principal = Depends(current_principal),
                    connection: Connection = Depends(get_connection)):
    return services.set_platform_ai(connection, principal, data)


@router.get("/companies/{company_alias}/ai-settings", response_model=CompanyAiSettings)
def company_ai(company: CompanyContext = Depends(company_context)):
    """Which model the AI agents use for this company (local unless the platform allows cloud AND the owner opted in)."""
    return services.get_company_ai(company)


@router.put("/companies/{company_alias}/ai-settings", response_model=CompanyAiSettings)
def set_company_ai(data: CloudOptIn, company: CompanyContext = Depends(company_context)):
    """Owner or admin: opt this company in or out of the cloud model."""
    return services.set_company_ai(company, data)
