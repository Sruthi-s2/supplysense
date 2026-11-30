"""Tables of the partners module, in the PostgreSQL schema "partners".

A partner is one record per business a company works with. It can be a customer, a supplier, or both.
It is either offline (not on SupplySense, documents entered by hand) or linked to another SupplySense
company (invited, then connected), so documents can later flow between the two directly.

Company ids from the companies module are stored as plain ids, without foreign keys across module
schemas (ADR 0004, rule 1).
"""

import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base

SCHEMA = "partners"


class ConnectionStatus(str, enum.Enum):
    OFFLINE = "offline"      # not linked to a SupplySense company
    INVITED = "invited"      # a connection request is waiting for the other company
    CONNECTED = "connected"  # both companies agreed; documents can flow directly


class PartnerStatus(str, enum.Enum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class RequestStatus(str, enum.Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    CANCELLED = "cancelled"


def _in_list(column: str, enum_cls: type[enum.Enum]) -> str:
    values = ", ".join(f"'{member.value}'" for member in enum_cls)
    return f"{column} IN ({values})"


class Partner(Base):
    """One business a company works with, seen from that company's side."""

    __tablename__ = "partners"
    __table_args__ = (
        UniqueConstraint("company_id", "name"),
        UniqueConstraint("company_id", "linked_company_id"),  # at most one record per linked company
        CheckConstraint("is_customer OR is_supplier", name="customer_or_supplier"),
        CheckConstraint(_in_list("connection_status", ConnectionStatus), name="connection_status_allowed"),
        # Offline partners have no linked company; invited and connected ones always do.
        CheckConstraint("(connection_status = 'offline') = (linked_company_id IS NULL)", name="link_matches_status"),
        CheckConstraint("linked_company_id IS NULL OR linked_company_id <> company_id", name="not_self"),
        CheckConstraint(_in_list("status", PartnerStatus), name="status_allowed"),
        CheckConstraint("payment_terms_days BETWEEN 0 AND 365", name="payment_terms_range"),
        CheckConstraint("credit_limit IS NULL OR credit_limit >= 0", name="credit_limit_positive"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)  # the company that owns this record
    name: Mapped[str] = mapped_column(String(200))
    is_customer: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    is_supplier: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    connection_status: Mapped[str] = mapped_column(String(20), server_default=ConnectionStatus.OFFLINE.value)
    linked_company_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), server_default="USD")
    payment_terms_days: Mapped[int] = mapped_column(Integer, server_default=text("30"))
    credit_limit: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(20), server_default=PartnerStatus.ACTIVE.value)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ConnectionRequest(Base):
    """A request from one company to connect with another. Visible to both companies."""

    __tablename__ = "connection_requests"
    __table_args__ = (
        CheckConstraint("from_company_id <> to_company_id", name="not_self"),
        CheckConstraint("as_customer OR as_supplier", name="customer_or_supplier"),
        CheckConstraint(_in_list("status", RequestStatus), name="status_allowed"),
        # Only one open request between the same two companies at a time.
        Index(
            "uq_connection_requests_pending_pair",
            "from_company_id",
            "to_company_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        Index(None, "to_company_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    from_company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    to_company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    from_partner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.partners.id", ondelete="CASCADE"))
    # How the inviting company sees the other one. On acceptance the other side gets the mirror image.
    as_customer: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    as_supplier: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    status: Mapped[str] = mapped_column(String(20), server_default=RequestStatus.PENDING.value)
    message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    responded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
