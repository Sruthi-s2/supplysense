"""Request and response shapes of the disputes module."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ReasonName = Literal["short_delivery", "price", "quality", "wrong_item", "other"]
StatusName = Literal["open", "proposed", "resolved", "withdrawn"]


class DisputeIn(BaseModel):
    """The buyer raises a dispute about one of its supplier invoices from a connected supplier."""

    supplier_invoice_id: uuid.UUID
    reason: ReasonName
    description: str = Field(min_length=1, max_length=2000)
    claimed_amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)


class ProposalIn(BaseModel):
    credit: Decimal = Field(ge=0, max_digits=14, decimal_places=2)  # 0 = "we do not agree to a credit"
    message: str = Field(min_length=1, max_length=2000)


class MessageIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class OptionalMessageIn(BaseModel):
    message: str | None = Field(default=None, max_length=2000)


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    side: Literal["buyer", "seller"]
    user_name: str | None
    kind: str
    amount: Decimal | None
    message: str | None
    created_at: datetime


class DisputeSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: str
    side: Literal["buyer", "seller"]  # which side the current company is on
    other_company: str
    status: StatusName
    escalated: bool
    reason: ReasonName
    currency: str
    invoice_total: Decimal
    claimed_amount: Decimal
    proposed_credit: Decimal | None
    agreed_credit: Decimal | None
    purchase_order_number: str
    invoice_number: str        # the current company's own invoice number
    invoice_id: uuid.UUID      # the current company's own invoice
    raised_at: datetime
    updated_at: datetime


class DisputeOut(DisputeSummary):
    description: str
    buyer_name: str
    seller_name: str
    supplier_invoice_number: str
    customer_invoice_number: str
    resolved_at: datetime | None
    waiting_for: Literal["buyer", "seller"] | None
    credit_note_limit: Decimal  # the seller's AR limit: larger credits need an owner or admin
    events: list[EventOut]
