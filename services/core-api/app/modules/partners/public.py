"""What other modules may use from the partners module (ADR 0004, rule 2)."""

import uuid
from dataclasses import dataclass

from sqlalchemy import Connection, select

from app.modules.partners.models import Partner


@dataclass(frozen=True)
class PartnerSummary:
    id: uuid.UUID
    name: str
    is_customer: bool
    is_supplier: bool
    currency: str
    payment_terms_days: int
    active: bool
    linked_company_id: uuid.UUID | None
    connected: bool  # both companies use SupplySense and agreed to connect: documents flow directly
    contact_email: str | None = None


_COLUMNS = (Partner.id, Partner.name, Partner.is_customer, Partner.is_supplier, Partner.currency,
            Partner.payment_terms_days, Partner.status, Partner.linked_company_id, Partner.connection_status, Partner.contact_email)


def _summary(row) -> PartnerSummary:
    return PartnerSummary(row.id, row.name, row.is_customer, row.is_supplier, row.currency, row.payment_terms_days,
                          row.status == "active", row.linked_company_id, row.connection_status == "connected",
                          row.contact_email)


def get_partner(connection: Connection, partner_id: uuid.UUID) -> PartnerSummary | None:
    """A partner of the current company (row-level security hides everyone else's)."""
    row = connection.execute(select(*_COLUMNS).where(Partner.id == partner_id)).first()
    return _summary(row) if row else None


def find_connected_partner(connection: Connection, other_company_id: uuid.UUID) -> PartnerSummary | None:
    """The current company's connected partner record for another SupplySense company, if there is one."""
    row = connection.execute(
        select(*_COLUMNS).where(Partner.linked_company_id == other_company_id, Partner.connection_status == "connected")
    ).first()
    return _summary(row) if row else None
