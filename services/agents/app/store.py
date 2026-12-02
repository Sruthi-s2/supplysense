"""The agents' own records (in the agents database, not the business database).

threads: which company and person a conversation belongs to, so nobody else can read or resume it.
The conversation itself (messages, pauses for approval) is kept by LangGraph's checkpointer.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.pool import StaticPool
from sqlalchemy import Column, DateTime, MetaData, String, Table, create_engine, insert, select, update

metadata = MetaData()

threads = Table(
    "threads", metadata,
    Column("id", String(36), primary_key=True),
    Column("company", String(100), nullable=False, index=True),
    Column("user_id", String(100), nullable=False),
    Column("title", String(200), nullable=False),
    Column("status", String(20), nullable=False),  # done | waiting (for an approval)
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)


class Store:
    def __init__(self, url: str):
        if url.startswith("sqlite"):  # tests and quick local runs: one shared in-memory database
            self.engine = create_engine(url, poolclass=StaticPool, connect_args={"check_same_thread": False})
        else:
            self.engine = create_engine(url.replace("postgresql://", "postgresql+psycopg://", 1), pool_pre_ping=True)
        metadata.create_all(self.engine)

    def new_thread(self, company: str, user_id: str, title: str) -> str:
        now = datetime.now(timezone.utc)
        thread_id = str(uuid.uuid4())
        with self.engine.begin() as db:
            db.execute(insert(threads).values(id=thread_id, company=company, user_id=user_id, title=title[:200],
                                              status="done", created_at=now, updated_at=now))
        return thread_id

    def thread(self, thread_id: str, company: str, user_id: str) -> dict | None:
        with self.engine.connect() as db:
            row = db.execute(select(threads).where(threads.c.id == thread_id, threads.c.company == company,
                                                   threads.c.user_id == user_id)).mappings().first()
        return dict(row) if row else None

    def set_status(self, thread_id: str, status: str) -> None:
        with self.engine.begin() as db:
            db.execute(update(threads).where(threads.c.id == thread_id).values(
                status=status, updated_at=datetime.now(timezone.utc)))
