"""Tables of the disputes module, in the PostgreSQL schema "disputes".

A dispute is about one invoice between two connected companies: the buyer's supplier invoice and the seller's
customer invoice are the same bill. One row is shared by both companies; row-level security shows it to the
buyer and to the seller (migration 0011). Every step is kept as an event, so both sides see the same history.

Flow: open (seller to answer) -> proposed (buyer to decide) -> resolved      (declined -> open again)
      the buyer may withdraw an open or proposed dispute.
"""

import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base

SCHEMA = "disputes"


class DisputeStatus(str, enum.Enum):
    OPEN = "open"            # waiting for the seller
    PROPOSED = "proposed"    # the seller proposed a credit; waiting for the buyer
    RESOLVED = "resolved"    # both sides agreed (agreed_credit is set)
    WITHDRAWN = "withdrawn"  # the buyer dropped it


class Reason(str, enum.Enum):
    SHORT_DELIVERY = "short_delivery"
    PRICE = "price"
    QUALITY = "quality"
    WRONG_ITEM = "wrong_item"
    OTHER = "other"


class EventKind(str, enum.Enum):
    RAISED = "raised"
    COMMENT = "comment"
    PROPOSAL = "proposal"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    ESCALATED = "escalated"
    WITHDRAWN = "withdrawn"


def _in_list(column: str, enum_cls: type[enum.Enum]) -> str:
    values = ", ".join(f"'{member.value}'" for member in enum_cls)
    return f"{column} IN ({values})"


class DocumentNumber(Base):
    __tablename__ = "document_numbers"
    __table_args__ = (
        CheckConstraint("document_type IN ('DSP')", name="document_type_allowed"),
        {"schema": SCHEMA},
    )

    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    document_type: Mapped[str] = mapped_column(String(4), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_number: Mapped[int] = mapped_column(Integer)


class Dispute(Base):
    __tablename__ = "disputes"
    __table_args__ = (
        UniqueConstraint("buyer_company_id", "number"),
        CheckConstraint(_in_list("status", DisputeStatus), name="status_allowed"),
        CheckConstraint(_in_list("reason", Reason), name="reason_allowed"),
        CheckConstraint("buyer_company_id <> seller_company_id", name="two_companies"),
        CheckConstraint("claimed_amount > 0 AND claimed_amount <= invoice_total", name="claim_within_invoice"),
        CheckConstraint("proposed_credit IS NULL OR (proposed_credit >= 0 AND proposed_credit <= invoice_total)",
                        name="proposal_within_invoice"),
        CheckConstraint("(status = 'resolved') = (agreed_credit IS NOT NULL)", name="agreed_when_resolved"),
        Index(None, "buyer_company_id", "status"),
        Index(None, "seller_company_id", "status"),
        Index(None, "supplier_invoice_id"),
        Index(None, "customer_invoice_id"),
        Index("uq_disputes_one_active", "supplier_invoice_id", unique=True,
              postgresql_where=text("status IN ('open', 'proposed')")),  # one dispute in progress per invoice
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    number: Mapped[str] = mapped_column(String(20))  # the buyer's number, DSP-2026-0001
    buyer_company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    seller_company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    buyer_name: Mapped[str] = mapped_column(String(200))
    seller_name: Mapped[str] = mapped_column(String(200))
    supplier_invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))      # the buyer's copy (payables)
    supplier_invoice_number: Mapped[str] = mapped_column(String(20))
    customer_invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))      # the seller's copy (sales)
    customer_invoice_number: Mapped[str] = mapped_column(String(20))
    purchase_order_number: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3))
    invoice_total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    reason: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(String(2000))
    claimed_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))           # what the buyer asks to be credited
    proposed_credit: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    agreed_credit: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(20), server_default=DisputeStatus.OPEN.value)
    escalated: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))  # owners/admins decide from now on
    raised_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    raised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class DisputeEvent(Base):
    """One step in a dispute's history. Never changed or deleted (the app account cannot update or delete)."""

    __tablename__ = "dispute_events"
    __table_args__ = (
        CheckConstraint(_in_list("kind", EventKind), name="kind_allowed"),
        Index(None, "dispute_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    dispute_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.disputes.id", ondelete="CASCADE"))
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))  # which side acted
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    user_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    kind: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    message: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
