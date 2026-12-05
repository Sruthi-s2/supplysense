"""Tables of the sales module, in the PostgreSQL schema "sales".

A sales order (SO) is what a customer ordered from this company. It either arrives from a connected
customer (their purchase order, sent through SupplySense) or is typed in by the sales team for an offline
customer. A customer invoice bills the customer for a shipped order.

Order flow:   new -> accepted -> shipped -> invoiced     (or rejected / cancelled)
Invoice flow: draft -> issued -> paid                     (or cancelled)

Totals are kept by database triggers (migration 0007), so they can never drift from the lines.

Ids from other modules (partners, the customer's purchase order) are stored as plain ids, with no foreign
keys across schemas (ADR 0004, rule 1). The customer's name is copied onto each document, so a sent
document keeps the name it had on the day.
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

SCHEMA = "sales"


class OrderStatus(str, enum.Enum):
    NEW = "new"              # arrived from a connected customer, waiting for the seller to accept or reject
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    SHIPPED = "shipped"      # the whole order was sent to the customer
    INVOICED = "invoiced"
    CANCELLED = "cancelled"


class InvoiceStatus(str, enum.Enum):
    DRAFT = "draft"
    ISSUED = "issued"        # sent to the customer; collections will track payment
    PAID = "paid"            # the customer paid (a connected customer's payment arrives by itself)
    CANCELLED = "cancelled"


def _in_list(column: str, enum_cls: type[enum.Enum]) -> str:
    values = ", ".join(f"'{member.value}'" for member in enum_cls)
    return f"{column} IN ({values})"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))


class DocumentNumber(Base):
    """The last number used per company, document type and year (SO-2026-0001, INV-2026-0001, ...)."""

    __tablename__ = "document_numbers"
    __table_args__ = (
        CheckConstraint("document_type IN ('SO', 'INV')", name="document_type_allowed"),
        {"schema": SCHEMA},
    )

    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    document_type: Mapped[str] = mapped_column(String(4), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_number: Mapped[int] = mapped_column(Integer)


class SalesOrder(Base):
    __tablename__ = "sales_orders"
    __table_args__ = (
        UniqueConstraint("company_id", "number"),
        UniqueConstraint("company_id", "source_purchase_order_id"),  # one sales order per incoming PO
        CheckConstraint(_in_list("status", OrderStatus), name="status_allowed"),
        CheckConstraint("total >= 0", name="total_positive"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        CheckConstraint("(source_company_id IS NULL) = (source_purchase_order_id IS NULL)", name="source_complete"),
        CheckConstraint("source_company_id IS NULL OR source_company_id <> company_id", name="source_not_self"),
        CheckConstraint("created_by IS NOT NULL OR source_purchase_order_id IS NOT NULL OR channel = 'api'",
                        name="has_origin"),
        CheckConstraint("channel IN ('supplysense', 'api', 'email', 'manual')", name="channel_allowed"),
        Index(None, "company_id", "status"),
        Index(None, "partner_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))  # the selling company
    number: Mapped[str] = mapped_column(String(20))
    partner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))  # the customer (partners module)
    customer_name: Mapped[str] = mapped_column(String(200))
    customer_reference: Mapped[str | None] = mapped_column(String(50), nullable=True)  # e.g. their PO number
    status: Mapped[str] = mapped_column(String(20), server_default=OrderStatus.NEW.value)
    currency: Mapped[str] = mapped_column(String(3), server_default="USD")
    order_date: Mapped[date] = mapped_column(Date, server_default=func.current_date())
    requested_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default=text("0"))
    # Set when the order came from a connected customer's purchase order (both or neither).
    source_company_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    source_purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # supplysense (a connected customer's PO), api (the partner API), email (Document inbox) or manual (typed in)
    channel: Mapped[str] = mapped_column(String(20), server_default="manual")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)  # empty if it arrived
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)  # accepted or rejected
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SalesOrderLine(Base):
    __tablename__ = "sales_order_lines"
    __table_args__ = (
        UniqueConstraint("sales_order_id", "line_no"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_positive"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    sales_order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.sales_orders.id", ondelete="CASCADE"))
    line_no: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(500))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    unit: Mapped[str] = mapped_column(String(20), server_default="each")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), Computed("round(quantity * unit_price, 2)", persisted=True))
    source_line_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)  # the customer's PO line
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)  # catalogue, later


class CustomerInvoice(Base):
    """A bill to a customer for a shipped sales order."""

    __tablename__ = "customer_invoices"
    __table_args__ = (
        UniqueConstraint("company_id", "number"),
        CheckConstraint(_in_list("status", InvoiceStatus), name="status_allowed"),
        CheckConstraint("total >= 0", name="total_positive"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        CheckConstraint("due_date >= invoice_date", name="due_after_invoice"),
        CheckConstraint("credit_amount >= 0 AND credit_amount <= total", name="credit_within_total"),
        Index(None, "company_id", "status"),
        Index(None, "sales_order_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    number: Mapped[str] = mapped_column(String(20))
    sales_order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.sales_orders.id"))
    partner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    customer_name: Mapped[str] = mapped_column(String(200))
    customer_reference: Mapped[str | None] = mapped_column(String(50), nullable=True)
    status: Mapped[str] = mapped_column(String(20), server_default=InvoiceStatus.DRAFT.value)
    currency: Mapped[str] = mapped_column(String(3), server_default="USD")
    invoice_date: Mapped[date] = mapped_column(Date, server_default=func.current_date())
    due_date: Mapped[date] = mapped_column(Date)  # invoice date + the customer's payment terms
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default=text("0"))
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    issued_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)  # can be less than total
    credit_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default=text("0"))  # agreed in a dispute
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CustomerInvoiceLine(Base):
    __tablename__ = "customer_invoice_lines"
    __table_args__ = (
        UniqueConstraint("invoice_id", "line_no"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_positive"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.customer_invoices.id", ondelete="CASCADE"))
    line_no: Mapped[int] = mapped_column(Integer)
    # Explicit short name: the generated one would pass PostgreSQL's 63-character limit.
    sales_order_line_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(f"{SCHEMA}.sales_order_lines.id", name="fk_customer_invoice_lines_so_line_id"), nullable=True
    )
    description: Mapped[str] = mapped_column(String(500))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    unit: Mapped[str] = mapped_column(String(20), server_default="each")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), Computed("round(quantity * unit_price, 2)", persisted=True))
