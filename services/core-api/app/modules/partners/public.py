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


def get_partner(connection: Connection, partner_id: uuid.UUID) -> PartnerSummary | None:
    """A partner of the current company (row-level security hides everyone else's)."""
    row = connection.execute(
        select(Partner.id, Partner.name, Partner.is_customer, Partner.is_supplier, Partner.currency,
               Partner.payment_terms_days, Partner.status, Partner.linked_company_id)
        .where(Partner.id == partner_id)
    ).first()
    if row is None:
        return None
    return PartnerSummary(row.id, row.name, row.is_customer, row.is_supplier, row.currency, row.payment_terms_days,
                          row.status == "active", row.linked_company_id)
