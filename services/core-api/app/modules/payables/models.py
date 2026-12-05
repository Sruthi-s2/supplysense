"""Tables of the payables module, in the PostgreSQL schema "payables".

A supplier invoice is a bill a company received from a supplier for a purchase order. Before it is paid it is
matched three ways: what was ordered (the PO), what arrived (goods receipts) and what is billed (the invoice).
Each invoice line keeps its match result, so anyone can see why an amount is or is not being paid.

Invoice flow: received -> matched or exception -> approved -> paid      (or rejected / cancelled)

invoice_total (what the supplier billed) and payable_total (what the match allows to be paid) are kept by a
database trigger (migration 0009). payable_total can never be more than invoice_total.

Ids from other modules (partners, the purchase order and its lines, the supplier's own invoice) are plain ids,
with no foreign keys across schemas (ADR 0004, rule 1).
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

SCHEMA = "payables"


class InvoiceStatus(str, enum.Enum):
    RECEIVED = "received"     # just arrived; matching runs straight away
    MATCHED = "matched"       # every line agrees with the PO and the receipts
    EXCEPTION = "exception"   # something does not agree: a person decides
    APPROVED = "approved"     # ready to pay the payable total
    PAID = "paid"
    REJECTED = "rejected"
    CANCELLED = "cancelled"   # withdrawn by the supplier


class MatchStatus(str, enum.Enum):
    MATCHED = "matched"
    NOT_RECEIVED = "not_received"  # billed for more than has arrived (and not already billed)
    PRICE_OVER = "price_over"      # unit price above the PO price plus the tolerance
    NOT_ON_PO = "not_on_po"        # not a line of the purchase order


def _in_list(column: str, enum_cls: type[enum.Enum]) -> str:
    values = ", ".join(f"'{member.value}'" for member in enum_cls)
    return f"{column} IN ({values})"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))


class DocumentNumber(Base):
    __tablename__ = "document_numbers"
    __table_args__ = (
        CheckConstraint("document_type IN ('SI')", name="document_type_allowed"),
        {"schema": SCHEMA},
    )

    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    document_type: Mapped[str] = mapped_column(String(4), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_number: Mapped[int] = mapped_column(Integer)


class SupplierInvoice(Base):
    __tablename__ = "supplier_invoices"
    __table_args__ = (
        UniqueConstraint("company_id", "number"),
        UniqueConstraint("company_id", "partner_id", "supplier_invoice_number",
                         name="uq_supplier_invoices_supplier_number"),  # the same bill twice is refused
        UniqueConstraint("company_id", "source_invoice_id"),
        CheckConstraint(_in_list("status", InvoiceStatus), name="status_allowed"),
        CheckConstraint("invoice_total >= 0 AND payable_total >= 0", name="totals_positive"),
        CheckConstraint("payable_total <= invoice_total", name="pay_at_most_invoiced"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        CheckConstraint("due_date >= invoice_date", name="due_after_invoice"),
        CheckConstraint("credited_amount >= 0 AND credited_amount <= invoice_total", name="credit_within_total"),
        CheckConstraint("(source_company_id IS NULL) = (source_invoice_id IS NULL)", name="source_complete"),
        CheckConstraint("created_by IS NOT NULL OR source_invoice_id IS NOT NULL OR channel = 'api'", name="has_origin"),
        CheckConstraint("channel IN ('supplysense', 'api', 'email', 'manual')", name="channel_allowed"),
        Index(None, "company_id", "status"),
        Index(None, "purchase_order_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))  # the buying company
    number: Mapped[str] = mapped_column(String(20))                     # our number, SI-2026-0001
    supplier_invoice_number: Mapped[str] = mapped_column(String(50))     # the number on the supplier's bill
    partner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    supplier_name: Mapped[str] = mapped_column(String(200))
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    purchase_order_number: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), server_default=InvoiceStatus.RECEIVED.value)
    currency: Mapped[str] = mapped_column(String(3), server_default="USD")
    invoice_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    invoice_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default=text("0"))
    payable_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default=text("0"))
    credited_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default=text("0"))  # credit note from a dispute
    matched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set when the invoice came from a connected supplier's SupplySense invoice (both or neither).
    source_company_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    source_invoice_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # supplysense (a connected supplier's invoice), api (the partner API), email (Document inbox) or manual
    channel: Mapped[str] = mapped_column(String(20), server_default="manual")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SupplierInvoiceLine(Base):
    __tablename__ = "supplier_invoice_lines"
    __table_args__ = (
        UniqueConstraint("invoice_id", "line_no"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_positive"),
        CheckConstraint("matched_quantity >= 0 AND matched_quantity <= quantity", name="matched_within_invoiced"),
        CheckConstraint("payable_amount >= 0", name="payable_positive"),
        CheckConstraint(f"match_status IS NULL OR {_in_list('match_status', MatchStatus)}", name="match_status_allowed"),
        Index(None, "purchase_order_line_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.supplier_invoices.id", ondelete="CASCADE"))
    line_no: Mapped[int] = mapped_column(Integer)
    purchase_order_line_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    description: Mapped[str] = mapped_column(String(500))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))        # billed
    unit: Mapped[str] = mapped_column(String(20), server_default="each")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 4))      # billed
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), Computed("round(quantity * unit_price, 2)", persisted=True))
    # The match result (set by matching.py):
    po_unit_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    matched_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), server_default=text("0"))  # received and not billed elsewhere
    payable_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default=text("0"))
    match_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    match_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
