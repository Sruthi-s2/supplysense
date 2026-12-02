"""Business rules of the companies module."""

from fastapi import HTTPException, status
from sqlalchemy import Connection, func, select, update
from sqlalchemy.dialects.postgresql import insert

from app.modules.companies import repositories
from app.modules.companies.models import Company, PlatformSetting
from app.modules.companies.schemas import (
    CloudOptIn,
    CompanyAiSettings,
    MeResponse,
    MyCompany,
    MyRolesInCompany,
    PlatformAiSettings,
    UserOut,
)
from app.shared.auth import CompanyContext, Principal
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
