"""Database access for the collections module. Row-level security limits every query to the current company."""

import uuid

from sqlalchemy import Connection, insert, select

from app.modules.collections.models import Reminder

REMINDER = Reminder.__table__.c


def sent_stages(connection: Connection, invoice_ids: list[uuid.UUID]) -> dict[uuid.UUID, list]:
    """Reminders already sent, per invoice, oldest first."""
    if not invoice_ids:
        return {}
    rows = connection.execute(
        select(*REMINDER).where(Reminder.invoice_id.in_(invoice_ids)).order_by(Reminder.created_at)
    ).all()
    result: dict[uuid.UUID, list] = {}
    for row in rows:
        result.setdefault(row.invoice_id, []).append(row)
    return result


def add_reminder(connection: Connection, values: dict):
    return connection.execute(insert(Reminder).values(**values).returning(*REMINDER)).one()
