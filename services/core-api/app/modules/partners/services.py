"""Business rules of the partners module."""

import uuid

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError

from app.modules.partners import repositories
from app.modules.partners.schemas import PartnerCreate, PartnerOut, PartnerUpdate
from app.shared.auth import CompanyContext

# Everyone with a role in the company can see partners; only these roles can change them.
MANAGE_ROLES = ("owner", "admin")


def list_partners(company: CompanyContext, kind: str | None, search: str | None, include_archived: bool):
    rows = repositories.list_partners(company.connection, kind=kind, search=search, include_archived=include_archived)
    return [PartnerOut.model_validate(row) for row in rows]


def get_partner(company: CompanyContext, partner_id: uuid.UUID) -> PartnerOut:
    row = repositories.get_partner(company.connection, partner_id)
    if row is None:  # another company's partner is invisible, so it looks the same as a missing one
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Partner not found")
    return PartnerOut.model_validate(row)


def create_partner(company: CompanyContext, data: PartnerCreate) -> PartnerOut:
    company.require_role(*MANAGE_ROLES)
    try:
        with company.connection.begin_nested():  # a failed insert must not spoil the rest of the request
            row = repositories.create_partner(company.connection, company.company_id, data.model_dump())
    except IntegrityError as error:
        raise _conflict(error) from error
    return PartnerOut.model_validate(row)


def update_partner(company: CompanyContext, partner_id: uuid.UUID, data: PartnerUpdate) -> PartnerOut:
    company.require_role(*MANAGE_ROLES)
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        return get_partner(company, partner_id)
    try:
        with company.connection.begin_nested():
            row = repositories.update_partner(company.connection, partner_id, changes)
    except IntegrityError as error:
        raise _conflict(error) from error
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Partner not found")
    return PartnerOut.model_validate(row)


def _conflict(error: IntegrityError) -> HTTPException:
    """Turns database rule violations into clear answers instead of a server error."""
    message = str(error.orig)
    if "uq_partners_company_id_name" in message:
        return HTTPException(status.HTTP_409_CONFLICT, "A partner with this name already exists")
    if "ck_partners_customer_or_supplier" in message:
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A partner must be a customer, a supplier, or both")
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "These partner details are not allowed")
