"""Request and response shapes of the payables module."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.disputes.public import DisputeRef

InvoiceStatusName = Literal["received", "matched", "exception", "approved", "paid", "rejected", "cancelled"]
ChannelName = Literal["supplysense", "api", "email", "manual"]
MatchStatusName = Literal["matched", "not_received", "price_over", "not_on_po"]


class InvoiceLineIn(BaseModel):
    purchase_order_line_id: uuid.UUID
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    unit_price: Decimal = Field(ge=0, max_digits=14, decimal_places=4)


class SupplierInvoiceIn(BaseModel):
    """A bill from a supplier that is not connected (paper, PDF or email), typed in against a purchase order."""

    purchase_order_id: uuid.UUID
    supplier_invoice_number: str = Field(min_length=1, max_length=50)
    invoice_date: date
    due_date: date | None = None  # invoice date + the supplier's payment terms if not given
    notes: str | None = Field(default=None, max_length=1000)
    lines: list[InvoiceLineIn] = Field(min_length=1, max_length=200)
    channel: Literal["manual", "email"] = "manual"  # email: approved from the Document inbox


class RejectIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class InvoiceLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    line_no: int
    purchase_order_line_id: uuid.UUID | None
    description: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    amount: Decimal
    po_unit_price: Decimal | None
    matched_quantity: Decimal
    payable_amount: Decimal
    match_status: MatchStatusName | None
    match_note: str | None


class SupplierInvoiceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: str
    supplier_invoice_number: str
    partner_id: uuid.UUID
    supplier_name: str
    purchase_order_id: uuid.UUID
    purchase_order_number: str
    status: InvoiceStatusName
    currency: str
    invoice_date: date
    due_date: date
    invoice_total: Decimal
    payable_total: Decimal
    credited_amount: Decimal  # credit note agreed in a dispute
    amount_to_pay: Decimal    # payable total, but never more than the bill after the credit
    connected: bool  # arrived from the supplier's SupplySense invoice
    channel: ChannelName
    created_at: datetime


class SupplierInvoiceOut(SupplierInvoiceSummary):
    notes: str | None
    matched_at: datetime | None
    created_by: uuid.UUID | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    paid_by: uuid.UUID | None
    paid_at: datetime | None
    paid_amount: Decimal | None
    rejection_reason: str | None
    price_tolerance_percent: Decimal
    payment_approval_limit: Decimal  # above this, AP needs an owner or admin to approve
    dispute: DisputeRef | None       # the latest dispute about this invoice
    lines: list[InvoiceLineOut]
