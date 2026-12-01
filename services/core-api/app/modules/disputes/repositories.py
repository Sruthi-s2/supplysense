"""Database access for the disputes module. Row-level security shows a dispute to its buyer and its seller only."""

import uuid

from sqlalchemy import Connection, func, insert, or_, select, text, update

from app.modules.disputes.models import Dispute, DisputeEvent

DISPUTE = Dispute.__table__.c
EVENT = DisputeEvent.__table__.c


def next_number(connection: Connection) -> str:
    return connection.execute(text("SELECT disputes.next_number('DSP')")).scalar_one()


def list_disputes(connection: Connection, status: str | None, search: str | None):
    query = select(*DISPUTE).order_by(Dispute.updated_at.desc())
    if status:
        query = query.where(Dispute.status == status)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(or_(Dispute.number.ilike(pattern), Dispute.buyer_name.ilike(pattern),
                                Dispute.seller_name.ilike(pattern), Dispute.purchase_order_number.ilike(pattern)))
    return connection.execute(query).all()


def get_dispute(connection: Connection, dispute_id: uuid.UUID, *, lock: bool = False):
    query = select(*DISPUTE).where(Dispute.id == dispute_id)
    if lock:
        query = query.with_for_update()
    return connection.execute(query).first()


def create_dispute(connection: Connection, values: dict):
    return connection.execute(insert(Dispute).values(**values).returning(*DISPUTE)).one()


def update_dispute(connection: Connection, dispute_id: uuid.UUID, values: dict) -> None:
    connection.execute(update(Dispute).where(Dispute.id == dispute_id).values(**values, updated_at=func.now()))


def add_event(connection: Connection, values: dict) -> None:
    # clock_timestamp, not now(): several steps in one transaction still get their real order
    connection.execute(insert(DisputeEvent).values(**values, created_at=func.clock_timestamp()))


def get_events(connection: Connection, dispute_id: uuid.UUID):
    return connection.execute(
        select(*EVENT).where(DisputeEvent.dispute_id == dispute_id).order_by(DisputeEvent.created_at, DisputeEvent.id)
    ).all()
