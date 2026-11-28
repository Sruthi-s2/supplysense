"""Business rules of the companies module."""

from sqlalchemy import Connection

from app.modules.companies import repositories
from app.modules.companies.schemas import MeResponse, MyCompany, MyRolesInCompany, UserOut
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
