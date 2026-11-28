"""Database access for the companies module. Row-level security is already set on the connection."""

import uuid

from sqlalchemy import Connection, func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by, insert

from app.modules.companies.models import Company, Membership, User


def upsert_user(connection: Connection, user_id: uuid.UUID, email: str, display_name: str) -> None:
    """Create the person's row on first sign-in, or refresh email and name from Keycloak."""
    statement = insert(User).values(id=user_id, email=email, display_name=display_name)
    statement = statement.on_conflict_do_update(
        index_elements=[User.id],
        set_={"email": email, "display_name": display_name, "updated_at": func.now()},
        where=(User.email != email) | (User.display_name != display_name),  # skip writes when nothing changed
    )
    connection.execute(statement)


def active_memberships_of(connection: Connection, user_id: uuid.UUID) -> list[tuple[str, str, list[str]]]:
    """(alias, name, roles) for every active company this person has an active role in."""
    roles = func.array_agg(aggregate_order_by(Membership.role, Membership.role))
    query = (
        select(Company.alias, Company.name, roles.label("roles"))
        .join(Membership, Membership.company_id == Company.id)
        .where(Membership.user_id == user_id, Membership.status == "active", Company.status == "active")
        .group_by(Company.alias, Company.name)
        .order_by(Company.name)
    )
    return [(row.alias, row.name, list(row.roles)) for row in connection.execute(query)]
