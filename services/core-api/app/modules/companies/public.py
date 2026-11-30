"""What other modules may use from the companies module (ADR 0004, rule 2).

Other modules never import this module's models or repositories directly; they call these functions.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import Connection, select

from app.modules.companies.models import DirectoryEntry, RoleSetting


@dataclass(frozen=True)
class CompanyCard:
    """A company's public business card: its SupplySense ID (alias) and name, nothing else."""

    company_id: uuid.UUID
    alias: str
    name: str


def find_company_card(connection: Connection, alias: str) -> CompanyCard | None:
    row = connection.execute(
        select(DirectoryEntry.company_id, DirectoryEntry.alias, DirectoryEntry.name).where(DirectoryEntry.alias == alias)
    ).first()
    return CompanyCard(*row) if row else None


def company_cards(connection: Connection, company_ids: set[uuid.UUID]) -> dict[uuid.UUID, CompanyCard]:
    if not company_ids:
        return {}
    rows = connection.execute(
        select(DirectoryEntry.company_id, DirectoryEntry.alias, DirectoryEntry.name)
        .where(DirectoryEntry.company_id.in_(company_ids))
    ).all()
    return {row.company_id: CompanyCard(*row) for row in rows}


def role_setting(connection: Connection, company_id: uuid.UUID, role: str, setting: str) -> dict | None:
    """A company's adjustment of one role (configuration), e.g. ("buyer", "po_approval_limit") -> {"amount": 1000}."""
    return connection.execute(
        select(RoleSetting.value).where(
            RoleSetting.company_id == company_id, RoleSetting.role == role, RoleSetting.setting == setting
        )
    ).scalar_one_or_none()
