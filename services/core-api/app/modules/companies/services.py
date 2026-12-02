"""Business rules of the companies module."""

import uuid
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import Connection, func, select, text, update
from sqlalchemy.dialects.postgresql import insert

from app.modules.companies import repositories
from app.modules.companies.models import Company, Membership, PlatformSetting, RoleSetting
from app.modules.companies.schemas import (
    CloudOptIn,
    CompanyAiSettings,
    CompanyStatusIn,
    InviteIn,
    InviteOut,
    LimitIn,
    MeResponse,
    MyCompany,
    MyRolesInCompany,
    PlatformAiSettings,
    PlatformCompany,
    RoleLimit,
    RolesIn,
    TeamMember,
    TeamOut,
    UserOut,
)
from app.shared.auth import CompanyContext, Principal
from app.shared.keycloak_admin import InviteFailed, KeycloakAdmin
from app.shared.tenancy import set_tenant_context


def _user_out(principal: Principal) -> UserOut:
    return UserOut(id=principal.user_id, username=principal.username, email=principal.email, name=principal.name)


def get_me(connection: Connection, principal: Principal) -> MeResponse:
    # No company is chosen yet: row-level security shows only this person's own memberships.
    set_tenant_context(connection, user_id=principal.user_id)

    if principal.email:  # keep our copy of the person in step with Keycloak
        repositories.upsert_user(connection, principal.user_id, principal.email, principal.name or principal.username)

    # A company is listed only if Keycloak (the token) and our database (an active role) both agree.
    companies = [
        MyCompany(alias=alias, name=name, roles=roles)
        for alias, name, roles in repositories.active_memberships_of(connection, principal.user_id)
        if alias in principal.organizations
    ]
    return MeResponse(user=_user_out(principal), platform_admin=principal.is_platform_admin, companies=companies)


def get_my_roles(company: CompanyContext) -> MyRolesInCompany:
    return MyRolesInCompany(
        company=MyCompany(alias=company.alias, name=company.name, roles=sorted(company.roles)),
        user=_user_out(company.principal),
    )


# Cloud AI switch (two levels) -----------------------------------------------------------
CLOUD_AI_KEY = "cloud_ai"
OWNER_ROLES = ("owner", "admin")


def _platform_cloud_enabled(connection: Connection) -> bool:
    value = connection.execute(select(PlatformSetting.value).where(PlatformSetting.key == CLOUD_AI_KEY)).scalar()
    return bool(value and value.get("enabled"))


def get_platform_ai(connection: Connection, principal: Principal) -> PlatformAiSettings:
    if not principal.is_platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Platform admins only")
    return PlatformAiSettings(cloud_enabled=_platform_cloud_enabled(connection))


def set_platform_ai(connection: Connection, principal: Principal, data: PlatformAiSettings) -> PlatformAiSettings:
    """Make a cloud model available to companies (each owner must still opt in), or withdraw it for everyone."""
    if not principal.is_platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Platform admins only")
    value = {"enabled": data.cloud_enabled}
    connection.execute(insert(PlatformSetting).values(key=CLOUD_AI_KEY, value=value, updated_by=principal.user_id)
                       .on_conflict_do_update(index_elements=["key"],
                                              set_={"value": value, "updated_by": principal.user_id,
                                                    "updated_at": func.now()}))
    return get_platform_ai(connection, principal)


def get_company_ai(company: CompanyContext) -> CompanyAiSettings:
    platform = _platform_cloud_enabled(company.connection)
    opted_in = bool(company.connection.execute(
        select(Company.cloud_ai_opt_in).where(Company.id == company.company_id)).scalar())
    return CompanyAiSettings(platform_cloud_enabled=platform, cloud_opt_in=opted_in, use_cloud=platform and opted_in,
                             company_name=company.name,
                             provider="Cloud model" if platform and opted_in else "Local model (Qwen)",
                             can_change=company.has_role(*OWNER_ROLES))


def set_company_ai(company: CompanyContext, data: CloudOptIn) -> CompanyAiSettings:
    company.require_role(*OWNER_ROLES)
    company.connection.execute(update(Company).where(Company.id == company.company_id)
                               .values(cloud_ai_opt_in=data.cloud_opt_in, updated_at=func.now()))
    return get_company_ai(company)


# Team & roles ------------------------------------------------------------------------------
# The limits a company can adjust (configuration of the fixed roles, ADR 0003), with the defaults the modules use.
LIMITS = [
    ("buyer", "po_approval_limit", "Purchase orders above this need an owner or admin to approve", "amount", "1000"),
    ("ap", "payment_approval_limit", "Supplier invoices above this need an owner or admin to approve", "amount",
     "1000"),
    ("ap", "price_tolerance_percent", "Price accepted above the purchase-order price (three-way matching)",
     "percent", "2"),
    ("ar", "credit_note_limit", "Credit notes above this need an owner or admin", "amount", "500"),
]


def get_team(company: CompanyContext) -> TeamOut:
    members = [TeamMember(user_id=r.user_id, name=r.display_name, email=r.email, roles=list(r.roles),
                          is_you=r.user_id == company.principal.user_id)
               for r in repositories.company_members(company.connection, company.company_id)]
    saved = {(r.role, r.setting): r.value for r in company.connection.execute(
        select(RoleSetting.role, RoleSetting.setting, RoleSetting.value)
        .where(RoleSetting.company_id == company.company_id))}
    limits = []
    for role, setting, label, unit, default in LIMITS:
        value = (saved.get((role, setting)) or {}).get(unit)
        limits.append(RoleLimit(role=role, setting=setting, label=label, unit=unit,
                                value=Decimal(str(value)) if value is not None else Decimal(default),
                                default=Decimal(default)))
    return TeamOut(members=members, limits=limits, can_manage=company.has_role(*OWNER_ROLES))


def set_roles(company: CompanyContext, user_id: uuid.UUID, data: RolesIn) -> TeamOut:
    """Replace a member's roles. Only owners grant or take away "owner"; a company always keeps an owner."""
    company.require_role(*OWNER_ROLES)
    current = {m.user_id: set(m.roles) for m in repositories.company_members(company.connection, company.company_id)}
    if user_id not in current and not repositories.ever_member(company.connection, company.company_id, user_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not a member of this company")
    before, after = current.get(user_id, set()), set(data.roles)
    if "owner" in before ^ after and not company.has_role("owner"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can make someone an owner or remove an owner")
    owners_after = sum(1 for uid, roles in current.items() if "owner" in (after if uid == user_id else roles))
    if "owner" in before and owners_after == 0:
        raise HTTPException(status.HTTP_409_CONFLICT, "The company must keep at least one owner")
    repositories.replace_roles(company.connection, company.company_id, user_id, before, after)
    return get_team(company)


def set_limit(company: CompanyContext, role: str, setting: str, data: LimitIn) -> TeamOut:
    company.require_role(*OWNER_ROLES)
    known = next((limit for limit in LIMITS if limit[:2] == (role, setting)), None)
    if known is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown role setting")
    if known[3] == "percent" and data.value > 100:
        raise HTTPException(422, "A percentage cannot be above 100")
    value = {known[3]: float(data.value)}
    company.connection.execute(
        insert(RoleSetting).values(company_id=company.company_id, role=role, setting=setting, value=value)
        .on_conflict_do_update(index_elements=["company_id", "role", "setting"],
                               set_={"value": value, "updated_at": func.now()}))
    return get_team(company)


# Platform: companies ---------------------------------------------------------------------
def _platform_admin(principal: Principal) -> None:
    if not principal.is_platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Platform admins only")


def list_companies(connection: Connection, principal: Principal) -> list[PlatformCompany]:
    """Every company, suspended ones included, with its status and size, never its business data."""
    _platform_admin(principal)
    result = []
    for company in connection.execute(text("SELECT * FROM companies.platform_company_list()")).all():
        # Act for the company in turn: its own row and memberships are protected by row-level security.
        set_tenant_context(connection, company_id=company.id, user_id=principal.user_id)
        row = connection.execute(select(Company.cloud_ai_opt_in, Company.created_at)
                                 .where(Company.id == company.id)).first()
        members = connection.execute(select(func.count(func.distinct(Membership.user_id))).where(
            Membership.company_id == company.id, Membership.status == "active")).scalar()
        result.append(PlatformCompany(alias=company.alias, name=company.name, status=company.status, members=members,
                                      cloud_ai_opt_in=row.cloud_ai_opt_in, created_at=row.created_at))
    set_tenant_context(connection, user_id=principal.user_id)
    return result


def set_company_status(connection: Connection, principal: Principal, alias: str,
                       data: CompanyStatusIn) -> list[PlatformCompany]:
    """Suspend a company (nobody can open it; data is kept) or reactivate it."""
    _platform_admin(principal)
    company_id = connection.execute(text("SELECT id FROM companies.platform_company_list() WHERE alias = :alias"),
                                    {"alias": alias}).scalar()
    if company_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Company not found")
    set_tenant_context(connection, company_id=company_id, user_id=principal.user_id)
    connection.execute(update(Company).where(Company.id == company_id).values(status=data.status,
                                                                             updated_at=func.now()))
    return list_companies(connection, principal)


def invite(company: CompanyContext, data: InviteIn, keycloak: KeycloakAdmin | None) -> InviteOut:
    """Invite someone by email: a sign-in in Keycloak (with a "choose your password" email if they are new),
    membership of the company's organization, and their roles here."""
    company.require_role(*OWNER_ROLES)
    if "owner" in data.roles and not company.has_role("owner"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can make someone an owner")
    if keycloak is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Invitations are not set up (CORE_API_KEYCLOAK_ADMIN_CLIENT_SECRET is empty)")
    email = data.email.strip().lower()
    first, _, last = data.name.strip().partition(" ")
    try:
        organization_id = company.connection.execute(
            select(Company.keycloak_org_id).where(Company.id == company.company_id)).scalar()
        user_id, email_sent = keycloak.invite(organization_id, email, first, last or first)
    except InviteFailed as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Could not create the sign-in: {error}")
    user_id = uuid.UUID(user_id)
    repositories.add_invited_user(company.connection, user_id, email, data.name.strip())
    current = {m.user_id: set(m.roles) for m in repositories.company_members(company.connection, company.company_id)}
    repositories.replace_roles(company.connection, company.company_id, user_id, current.get(user_id, set()),
                               current.get(user_id, set()) | set(data.roles))
    return InviteOut(team=get_team(company), email_sent=email_sent)
