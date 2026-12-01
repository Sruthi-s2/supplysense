"""Request and response shapes of the collections module."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

StageName = Literal["before_due", "due", "overdue_7", "overdue_14", "overdue_30"]
BucketName = Literal["not_due", "days_1_7", "days_8_14", "days_15_30", "days_over_30"]


class ReminderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID
    invoice_number: str
    customer_name: str
    stage: StageName
    days_from_due: int
    amount_due: Decimal
    currency: str
    delivery: Literal["email", "no_email", "not_sent"]
    sent_to: str | None
    subject: str
    created_at: datetime


class ReceivableOut(BaseModel):
    invoice_id: uuid.UUID
    number: str
    partner_id: uuid.UUID
    customer_name: str
    customer_reference: str | None
    connected: bool
    currency: str
    invoice_date: date
    due_date: date
    total: Decimal
    credit_amount: Decimal
    paid_amount: Decimal
    outstanding: Decimal
    days_overdue: int  # negative: days until due
    bucket: BucketName
    last_reminder_stage: StageName | None
    last_reminder_at: datetime | None
    next_stage: StageName | None
    next_reminder_on: date | None
    late_risk: float | None = None         # chance of being paid more than 7 days late (ML service); advisory
    late_risk_reason: str | None = None


class RiskModelOut(BaseModel):
    trained_at: str
    trained_on: int
    metrics: dict


class ReceivablesOut(BaseModel):
    as_of: date
    total_outstanding: Decimal
    overdue_outstanding: Decimal
    buckets: dict[BucketName, Decimal]
    invoices: list[ReceivableOut]
    risk_model: RiskModelOut | None = None  # None: no model for this company, or the ML service is off


class RunResultOut(BaseModel):
    as_of: date
    sent: list[ReminderOut]


class PaymentIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
