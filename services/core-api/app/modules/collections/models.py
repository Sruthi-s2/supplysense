"""Tables of the collections module, in the PostgreSQL schema "collections".

A reminder is one message sent to a customer about an unpaid invoice, at one stage of the reminder schedule.
Each stage is sent at most once per invoice (unique invoice + stage), and a sent reminder is never changed
(the app account cannot update or delete reminders).
"""

import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, Numeric, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base

SCHEMA = "collections"


class Stage(str, enum.Enum):
    BEFORE_DUE = "before_due"   # 3 days before the due date
    DUE = "due"                 # on the due date
    OVERDUE_7 = "overdue_7"
    OVERDUE_14 = "overdue_14"
    OVERDUE_30 = "overdue_30"


class Delivery(str, enum.Enum):
    EMAIL = "email"        # sent to the customer's contact address
    NO_EMAIL = "no_email"  # the customer has no contact address: recorded only
    NOT_SENT = "not_sent"  # email is not set up (or failed): recorded only


def _in_list(column: str, enum_cls: type[enum.Enum]) -> str:
    values = ", ".join(f"'{member.value}'" for member in enum_cls)
    return f"{column} IN ({values})"


class Reminder(Base):
    __tablename__ = "reminders"
    __table_args__ = (
        UniqueConstraint("invoice_id", "stage"),
        CheckConstraint(_in_list("stage", Stage), name="stage_allowed"),
        CheckConstraint(_in_list("delivery", Delivery), name="delivery_allowed"),
        CheckConstraint("amount_due > 0", name="amount_positive"),
        Index(None, "company_id", "created_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))  # the selling company
    invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))  # sales.customer_invoices (no cross-schema key)
    invoice_number: Mapped[str] = mapped_column(String(20))
    partner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    customer_name: Mapped[str] = mapped_column(String(200))
    stage: Mapped[str] = mapped_column(String(20))
    days_from_due: Mapped[int] = mapped_column(Integer)  # negative before the due date
    amount_due: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3))
    delivery: Mapped[str] = mapped_column(String(20))
    sent_to: Mapped[str | None] = mapped_column(String(320), nullable=True)
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)  # empty when the job sent it
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
