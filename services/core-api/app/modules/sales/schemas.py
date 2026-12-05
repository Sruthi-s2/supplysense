"""Request and response shapes of the sales module."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.collections.public import ReminderRef
from app.modules.disputes.public import DisputeRef

from app.modules.purchasing.schemas import LineIn

ChannelName = Literal["supplysense", "api", "email", "manual"]
OrderStatusName = Literal["new", "accepted", "rejected", "shipped", "invoiced", "cancelled"]
InvoiceStatusName = Literal["draft", "issued", "paid", "cancelled"]


class SalesOrderIn(BaseModel):
    """A sales order typed in by the sales team, for a customer that does not send POs through SupplySense."""

    partner_id: uuid.UUID
    customer_reference: str | None = Field(default=None, max_length=50)  # e.g. their PO number from an email
    requested_date: date | None = None
    notes: str | None = Field(default=None, max_length=1000)
    lines: list[LineIn] = Field(min_length=1, max_length=200)
    channel: Literal["manual", "email"] = "manual"  # email: approved from the Document inbox


class RejectIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class OrderLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID | None
    line_no: int
    description: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    amount: Decimal


class SalesOrderSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: str
    partner_id: uuid.UUID
    customer_name: str
    customer_reference: str | None
    status: OrderStatusName
    currency: str
    order_date: date
    requested_date: date | None
    total: Decimal
    connected: bool  # arrived from the customer's purchase order on SupplySense
    channel: ChannelName  # where it came from: SupplySense, the partner API, email or typed in
    created_at: datetime


class InvoiceLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    line_no: int
    sales_order_line_id: uuid.UUID | None
    description: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    amount: Decimal


class InvoiceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: str
    sales_order_id: uuid.UUID
    partner_id: uuid.UUID
    customer_name: str
    customer_reference: str | None
    status: InvoiceStatusName
    currency: str
    invoice_date: date
    due_date: date
    total: Decimal
    created_at: datetime


class InvoiceOut(InvoiceSummary):
    sales_order_number: str
    connected: bool  # the customer is connected: their payment arrives through SupplySense
    notes: str | None
    created_by: uuid.UUID
    issued_by: uuid.UUID | None
    issued_at: datetime | None
    cancelled_at: datetime | None
    paid_at: datetime | None
    paid_amount: Decimal | None  # a connected customer pays only what they received
    credit_amount: Decimal       # credit note agreed in a dispute
    dispute: DisputeRef | None   # the latest dispute about this invoice
    reminders: list[ReminderRef]  # payment reminders sent (collections)
    lines: list[InvoiceLineOut]


class SalesOrderOut(SalesOrderSummary):
    notes: str | None
    created_by: uuid.UUID | None
    decided_by: uuid.UUID | None
    decided_at: datetime | None
    rejection_reason: str | None
    shipped_at: datetime | None
    cancelled_at: datetime | None
    lines: list[OrderLineOut]
    invoices: list[InvoiceSummary]


class InvoiceCreateIn(BaseModel):
    invoice_date: date | None = None  # today if not given; the due date adds the customer's payment terms
    notes: str | None = Field(default=None, max_length=1000)
