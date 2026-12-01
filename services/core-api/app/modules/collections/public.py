"""What other modules may use from the collections module (ADR 0004, rule 2)."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import Connection, select

from app.modules.collections.models import Reminder


class ReminderRef(BaseModel):
    """A reminder sent for an invoice, shown on the invoice."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    stage: str
    days_from_due: int
    amount_due: Decimal
    delivery: str
    sent_to: str | None
    subject: str
    created_at: datetime


def reminders_for_invoice(connection: Connection, invoice_id: uuid.UUID) -> list[ReminderRef]:
    rows = connection.execute(
        select(Reminder.id, Reminder.stage, Reminder.days_from_due, Reminder.amount_due, Reminder.delivery,
               Reminder.sent_to, Reminder.subject, Reminder.created_at)
        .where(Reminder.invoice_id == invoice_id).order_by(Reminder.created_at)
    ).all()
    return [ReminderRef.model_validate(row) for row in rows]
