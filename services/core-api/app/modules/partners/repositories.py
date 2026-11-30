"""Database access for the partners module. Row-level security is already set on the connection,
so every query here sees only the current company's partners."""

import uuid

from sqlalchemy import Connection, func, insert, or_, select, update

from app.modules.partners.models import Partner

COLUMNS = [Partner.__table__.c[name] for name in (
    "id", "name", "is_customer", "is_supplier", "connection_status", "contact_email", "currency",
    "payment_terms_days", "credit_limit", "status", "created_at", "updated_at",
)]


def list_partners(connection: Connection, *, kind: str | None, search: str | None, include_archived: bool):
    query = select(*COLUMNS).order_by(func.lower(Partner.name))
    if kind == "customer":
        query = query.where(Partner.is_customer)
    elif kind == "supplier":
        query = query.where(Partner.is_supplier)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(or_(Partner.name.ilike(pattern), Partner.contact_email.ilike(pattern)))
    if not include_archived:
        query = query.where(Partner.status == "active")
    return connection.execute(query).all()


def get_partner(connection: Connection, partner_id: uuid.UUID):
    return connection.execute(select(*COLUMNS).where(Partner.id == partner_id)).first()


def create_partner(connection: Connection, company_id: uuid.UUID, values: dict):
    statement = insert(Partner).values(company_id=company_id, **values).returning(*COLUMNS)
    return connection.execute(statement).one()


def update_partner(connection: Connection, partner_id: uuid.UUID, values: dict):
    statement = (
        update(Partner).where(Partner.id == partner_id)
        .values(**values, updated_at=func.now())
        .returning(*COLUMNS)
    )
    return connection.execute(statement).first()
