"""What other modules may use from the disputes module (ADR 0004, rule 2)."""

import uuid

from pydantic import BaseModel, ConfigDict
from sqlalchemy import Connection, select

from app.modules.disputes.models import Dispute


class DisputeRef(BaseModel):
    """A short reference to a dispute, shown on the invoice it is about."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: str
    status: str
    escalated: bool


def _latest(connection: Connection, column, invoice_id: uuid.UUID) -> DisputeRef | None:
    row = connection.execute(
        select(Dispute.id, Dispute.number, Dispute.status, Dispute.escalated)
        .where(column == invoice_id).order_by(Dispute.raised_at.desc()).limit(1)
    ).first()
    return DisputeRef.model_validate(row) if row else None


def latest_dispute_for_supplier_invoice(connection: Connection, invoice_id: uuid.UUID) -> DisputeRef | None:
    return _latest(connection, Dispute.supplier_invoice_id, invoice_id)


def latest_dispute_for_customer_invoice(connection: Connection, invoice_id: uuid.UUID) -> DisputeRef | None:
    return _latest(connection, Dispute.customer_invoice_id, invoice_id)
