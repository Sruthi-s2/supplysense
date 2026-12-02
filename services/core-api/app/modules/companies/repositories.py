"""Database access for the companies module. Row-level security is already set on the connection."""

import uuid

from sqlalchemy import Connection, func, select, update
from sqlalchemy.dialects.postgresql import aggregate_order_by, insert
from sqlalchemy.exc import IntegrityError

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


def company_members(connection: Connection, company_id: uuid.UUID):
    """Each active member of the company with their active roles (rows: user_id, display_name, email, roles)."""
    roles = func.array_agg(aggregate_order_by(Membership.role, Membership.role))
    return connection.execute(
        select(User.id.label("user_id"), User.display_name, User.email, roles.label("roles"))
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.company_id == company_id, Membership.status == "active")
        .group_by(User.id, User.display_name, User.email)
        .order_by(User.display_name)
    ).all()


def replace_roles(connection: Connection, company_id: uuid.UUID, user_id: uuid.UUID, before: set[str],
                  after: set[str]) -> None:
    """Removed roles are kept as "removed" (history); added ones are inserted or switched back on."""
    for role in before - after:
        connection.execute(update(Membership).where(Membership.company_id == company_id, Membership.user_id == user_id,
                                                    Membership.role == role)
                           .values(status="removed", updated_at=func.now()))
    for role in after - before:
        connection.execute(insert(Membership).values(company_id=company_id, user_id=user_id, role=role)
                           .on_conflict_do_update(index_elements=["company_id", "user_id", "role"],
                                                  set_={"status": "active", "updated_at": func.now()}))


def ever_member(connection: Connection, company_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    """Has this person ever had a role here (also removed ones)? Lets an owner give a removed member roles again."""
    return connection.execute(select(Membership.id).where(Membership.company_id == company_id,
                                                          Membership.user_id == user_id).limit(1)).first() is not None


def add_invited_user(connection: Connection, user_id: uuid.UUID, email: str, display_name: str) -> None:
    """Our copy of an invited person (refreshed from Keycloak when they first sign in). Kept as is if it exists."""
    # A plain insert in a savepoint: row-level security hides people of other companies, so "ON CONFLICT" cannot
    # check them; if the person already exists (signed in elsewhere), the insert fails and their row is kept.
    try:
        with connection.begin_nested():
            connection.execute(insert(User).values(id=user_id, email=email, display_name=display_name))
    except IntegrityError:
        pass
