"""Endpoints of the companies module."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import Connection

from app.modules.companies import services
from app.modules.companies.schemas import (CloudOptIn, CompanyAiSettings, CompanyStatusIn, DemoRequestIn, DemoRequestOut,
                                           DemoRequestReceived, DemoRequestStatusIn, InviteIn, InviteOut, LimitIn,
                                           MeResponse, MyRolesInCompany, OnboardIn, OnboardOut, PlatformAiSettings,
                                           PlatformCompany, RolesIn, TeamOut)
from app.shared.auth import CompanyContext, Principal, company_context, current_principal
from app.shared.db import get_connection
from app.shared.keycloak_admin import KeycloakAdmin, get_keycloak_admin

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


@router.get("/companies/{company_alias}/team", response_model=TeamOut)
def team(company: CompanyContext = Depends(company_context)):
    """The company's members with their roles, and the adjustable limits of the roles."""
    return services.get_team(company)


@router.put("/companies/{company_alias}/team/{user_id}/roles", response_model=TeamOut)
def set_roles(user_id: uuid.UUID, data: RolesIn, company: CompanyContext = Depends(company_context)):
    """Replace a member's roles (owner or admin). No roles = removed from the company."""
    return services.set_roles(company, user_id, data)


@router.put("/companies/{company_alias}/role-settings/{role}/{setting}", response_model=TeamOut)
def set_limit(role: str, setting: str, data: LimitIn, company: CompanyContext = Depends(company_context)):
    """Change one role limit, e.g. buyer / po_approval_limit (owner or admin)."""
    return services.set_limit(company, role, setting, data)


@router.get("/platform/companies", response_model=list[PlatformCompany])
def platform_companies(principal: Principal = Depends(current_principal), connection: Connection = Depends(get_connection)):
    """Every company with its status and number of members (platform admins only; no business data)."""
    return services.list_companies(connection, principal)


@router.put("/platform/companies/{alias}/status", response_model=list[PlatformCompany])
def platform_company_status(alias: str, data: CompanyStatusIn, principal: Principal = Depends(current_principal),
                            connection: Connection = Depends(get_connection)):
    """Suspend a company (nobody can open it; its data is kept) or reactivate it."""
    return services.set_company_status(connection, principal, alias, data)


@router.post("/companies/{company_alias}/team/invite", response_model=InviteOut, status_code=201)
def invite(data: InviteIn, company: CompanyContext = Depends(company_context),
           keycloak: KeycloakAdmin | None = Depends(get_keycloak_admin)):
    """Invite a person by email with their roles (owner or admin). New people get an email to choose a password."""
    return services.invite(company, data, keycloak)


# No self sign-up: the public website asks for a demo; a platform admin onboards the company -------------
@router.post("/public/demo-requests", response_model=DemoRequestReceived, status_code=201)
def request_demo(data: DemoRequestIn, connection: Connection = Depends(get_connection)):
    """The landing page's "Request a demo" form. No sign-in; the platform team is emailed."""
    return services.request_demo(connection, data)


@router.get("/platform/demo-requests", response_model=list[DemoRequestOut])
def demo_requests(principal: Principal = Depends(current_principal), connection: Connection = Depends(get_connection)):
    """Platform admins: every demo request, newest first."""
    return services.list_demo_requests(connection, principal)


@router.put("/platform/demo-requests/{request_id}/status", response_model=list[DemoRequestOut])
def demo_request_status(request_id: uuid.UUID, data: DemoRequestStatusIn,
                        principal: Principal = Depends(current_principal),
                        connection: Connection = Depends(get_connection)):
    """Mark a request as contacted or declined (or new again)."""
    return services.set_demo_request_status(connection, principal, request_id, data)


@router.post("/platform/companies", response_model=OnboardOut, status_code=201)
def onboard(data: OnboardIn, principal: Principal = Depends(current_principal),
            connection: Connection = Depends(get_connection),
            keycloak: KeycloakAdmin | None = Depends(get_keycloak_admin)):
    """Onboard a company: its Keycloak organization, the company, and an invitation to its first owner."""
    return services.onboard_company(connection, principal, data, keycloak)
