"""Tables of the purchasing module, in the PostgreSQL schema "purchasing".

A purchase order (PO) is what a company orders from a supplier. A goods receipt records what actually
arrived. Together with the supplier's invoice they form the three-way match.

Two numbers are kept by database triggers (migration 0006), so they can never drift from the lines:
  purchase_orders.total                  = sum of its lines' amounts
  purchase_order_lines.received_quantity = sum of the goods receipt lines for that line

Partner ids from the partners module are stored as plain ids (ADR 0004, rule 1). The supplier's name is
copied onto the PO, so a printed or sent PO keeps the name it had on the day.
"""

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Computed,
    Date,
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

SCHEMA = "purchasing"


class POStatus(str, enum.Enum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"  # over the company's approval limit
    APPROVED = "approved"
    SENT = "sent"                          # sent to the supplier
    PARTIALLY_RECEIVED = "partially_received"
    RECEIVED = "received"
    CANCELLED = "cancelled"


class SupplierStatus(str, enum.Enum):
    """What a connected supplier has done with a sent PO (their sales order's status). Information only."""

    NEW = "new"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    SHIPPED = "shipped"      # on its way; the buyer still records the goods receipt when it arrives
    INVOICED = "invoiced"
    CANCELLED = "cancelled"


def _in_list(column: str, enum_cls: type[enum.Enum]) -> str:
    values = ", ".join(f"'{member.value}'" for member in enum_cls)
    return f"{column} IN ({values})"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))


class DocumentNumber(Base):
    """The last number used per company, document type and year (PO-2026-0001, GR-2026-0001, ...)."""

    __tablename__ = "document_numbers"
    __table_args__ = (
        CheckConstraint("document_type IN ('PO', 'GR')", name="document_type_allowed"),
        {"schema": SCHEMA},
    )

    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    document_type: Mapped[str] = mapped_column(String(4), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_number: Mapped[int] = mapped_column(Integer)


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("company_id", "number"),
        CheckConstraint(_in_list("status", POStatus), name="status_allowed"),
        CheckConstraint("total >= 0", name="total_positive"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        CheckConstraint(f"supplier_status IS NULL OR {_in_list('supplier_status', SupplierStatus)}",
                        name="supplier_status_allowed"),
        Index(None, "company_id", "status"),
        Index(None, "partner_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))  # the buying company
    number: Mapped[str] = mapped_column(String(20))
    partner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))  # the supplier (partners module)
    supplier_name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), server_default=POStatus.DRAFT.value)
    currency: Mapped[str] = mapped_column(String(3), server_default="USD")
    order_date: Mapped[date] = mapped_column(Date, server_default=func.current_date())
    expected_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default=text("0"))
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Only for connected suppliers: kept up to date by the sales module through purchasing/public.py.
    supplier_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    supplier_status_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PurchaseOrderLine(Base):
    __tablename__ = "purchase_order_lines"
    __table_args__ = (
        UniqueConstraint("purchase_order_id", "line_no"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_positive"),
        CheckConstraint("received_quantity >= 0", name="received_positive"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.purchase_orders.id", ondelete="CASCADE"))
    line_no: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(500))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    unit: Mapped[str] = mapped_column(String(20), server_default="each")  # kg, box, each, ...
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), Computed("round(quantity * unit_price, 2)", persisted=True))
    received_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), server_default=text("0"))
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)  # catalogue, later


class GoodsReceipt(Base):
    """A delivery that arrived against a PO."""

    __tablename__ = "goods_receipts"
    __table_args__ = (
        UniqueConstraint("company_id", "number"),
        Index(None, "purchase_order_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    number: Mapped[str] = mapped_column(String(20))
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.purchase_orders.id"))
    received_date: Mapped[date] = mapped_column(Date, server_default=func.current_date())
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GoodsReceiptLine(Base):
    __tablename__ = "goods_receipt_lines"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        Index(None, "purchase_order_line_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    goods_receipt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.goods_receipts.id", ondelete="CASCADE"))
    # Explicit short name: the generated one would pass PostgreSQL's 63-character limit.
    purchase_order_line_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.purchase_order_lines.id", name="fk_goods_receipt_lines_po_line_id")
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
