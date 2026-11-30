"""Request and response shapes of the purchasing module."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

POStatusName = Literal["draft", "pending_approval", "approved", "sent", "partially_received", "received", "cancelled"]


class LineIn(BaseModel):
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    unit: str = Field(default="each", min_length=1, max_length=20)
    unit_price: Decimal = Field(ge=0, max_digits=14, decimal_places=4)

    @field_validator("description", "unit")
    @classmethod
    def strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Cannot be empty")
        return value


class PurchaseOrderIn(BaseModel):
    """A draft purchase order. Saving again replaces the header and all lines."""

    partner_id: uuid.UUID
    expected_date: date | None = None
    notes: str | None = Field(default=None, max_length=1000)
    lines: list[LineIn] = Field(default_factory=list, max_length=200)


class LineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    line_no: int
    description: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    amount: Decimal
    received_quantity: Decimal


class PurchaseOrderSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: str
    partner_id: uuid.UUID
    supplier_name: str
    status: POStatusName
    currency: str
    order_date: date
    expected_date: date | None
    total: Decimal
    created_at: datetime


class PurchaseOrderOut(PurchaseOrderSummary):
    notes: str | None
    created_by: uuid.UUID
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    sent_at: datetime | None
    cancelled_at: datetime | None
    approval_limit: Decimal  # above this, people other than owner or admin need approval
    lines: list[LineOut]
