"""Request and response shapes of the partner API: the key screens (our people) and the API itself (partners)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

Scope = Literal["orders:write", "invoices:write", "read"]


# Our side: managing a partner's key --------------------------------------------------

class ApiKeyCreate(BaseModel):
    expires_in_days: int = Field(default=365, ge=1, le=730)


class ApiKeyOut(BaseModel):
    id: uuid.UUID
    prefix: str             # shown so people can tell keys apart; the rest of the key is never shown again
    scopes: list[Scope]
    expires_at: datetime
    revoked_at: datetime | None
    last_used_at: datetime | None
    created_at: datetime
    active: bool


class ApiKeyCreated(ApiKeyOut):
    key: str  # the full key, shown this once


class ApiCallOut(BaseModel):
    method: str
    path: str
    status_code: int
    created_at: datetime


# The partner's side: what its system sends and gets back ----------------------------

class Caller(BaseModel):
    company: str   # the SupplySense company this key belongs to
    partner: str   # how that company knows the caller
    scopes: list[Scope]


class OrderLineIn(BaseModel):
    sku: str = Field(min_length=1, max_length=40)
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    unit_price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=4)  # else our list price


class OrderIn(BaseModel):
    order_reference: str = Field(min_length=1, max_length=50)  # their purchase order number
    requested_date: date | None = None
    notes: str | None = Field(default=None, max_length=1000)
    lines: list[OrderLineIn] = Field(min_length=1, max_length=200)


class OrderOut(BaseModel):
    id: uuid.UUID
    number: str             # our sales order number
    order_reference: str | None
    status: Literal["new", "accepted", "rejected", "shipped", "invoiced", "cancelled"]
    currency: str
    total: Decimal
    rejection_reason: str | None
    created_at: datetime


class InvoiceLineIn(BaseModel):
    line_no: int = Field(ge=1)  # the line number on our purchase order
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    unit_price: Decimal = Field(ge=0, max_digits=14, decimal_places=4)


class InvoiceIn(BaseModel):
    purchase_order_number: str = Field(min_length=1, max_length=20)
    invoice_number: str = Field(min_length=1, max_length=50)
    invoice_date: date
    due_date: date | None = None  # else invoice date + the payment terms agreed with you
    notes: str | None = Field(default=None, max_length=1000)
    lines: list[InvoiceLineIn] = Field(min_length=1, max_length=200)


class InvoiceOut(BaseModel):
    id: uuid.UUID
    number: str             # our reference
    invoice_number: str     # theirs
    purchase_order_number: str
    status: Literal["in_review", "approved", "paid", "rejected", "cancelled"]
    currency: str
    invoice_total: Decimal
    paid_amount: Decimal | None
    rejection_reason: str | None
    created_at: datetime


class ProductOut(BaseModel):
    sku: str
    name: str
    unit: str
    unit_price: Decimal  # list price
    currency: str


class PurchaseOrderLineOut(BaseModel):
    line_no: int
    description: str
    quantity: Decimal
    unit: str
    unit_price: Decimal        # agreed on the purchase order
    received_quantity: Decimal  # what has arrived so far


class PurchaseOrderOut(BaseModel):
    number: str
    status: str
    currency: str
    lines: list[PurchaseOrderLineOut]
