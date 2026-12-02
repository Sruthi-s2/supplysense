"""The agents' own records (in the agents database, not the business database).

runs:       one conversation or one workflow run: company, who started it, and whether it waits for an approval.
            The messages and the pause itself are kept by LangGraph's checkpointer under the same id.
workflows:  each company's settings for the built-in workflows (on/off, time of day) and when each last ran.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (Boolean, Column, Date, DateTime, MetaData, String, Table, and_, create_engine, insert, or_,
                        select, update)
from sqlalchemy.pool import StaticPool

metadata = MetaData()

runs = Table(
    "runs", metadata,
    Column("id", String(36), primary_key=True),
    Column("company", String(100), nullable=False, index=True),
    Column("user_id", String(100), nullable=False),     # who started it; "agent" for a scheduled workflow
    Column("kind", String(20), nullable=False),         # chat | workflow
    Column("workflow", String(50)),                     # which workflow, for kind = workflow
    Column("title", String(200), nullable=False),
    Column("status", String(20), nullable=False),       # done | waiting (for an approval) | failed
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

workflows = Table(
    "workflows", metadata,
    Column("company", String(100), primary_key=True),
    Column("key", String(50), primary_key=True),
    Column("enabled", Boolean, nullable=False),
    Column("run_at", String(5), nullable=False),        # "HH:MM", in the service's time zone
    Column("last_run_on", Date),
    Column("updated_by", String(100)),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

AGENT_USER = "agent"


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Store:
    def __init__(self, url: str):
        if url.startswith("sqlite"):  # tests and quick local runs: one shared in-memory database
            self.engine = create_engine(url, poolclass=StaticPool, connect_args={"check_same_thread": False})
        else:
            self.engine = create_engine(url.replace("postgresql://", "postgresql+psycopg://", 1), pool_pre_ping=True)
        metadata.create_all(self.engine)

    # Runs -------------------------------------------------------------------
    def new_run(self, company: str, user_id: str, title: str, kind: str = "chat", workflow: str | None = None) -> str:
        run_id = str(uuid.uuid4())
        with self.engine.begin() as db:
            db.execute(insert(runs).values(id=run_id, company=company, user_id=user_id, kind=kind, workflow=workflow,
                                           title=title[:200], status="done", created_at=_now(), updated_at=_now()))
        return run_id

    def run(self, run_id: str, company: str, user_id: str) -> dict | None:
        """A run this person may see: their own conversations, and every workflow run of the company."""
        with self.engine.connect() as db:
            row = db.execute(select(runs).where(runs.c.id == run_id, runs.c.company == company,
                                                self._visible(user_id))).mappings().first()
        return dict(row) if row else None

    def list_runs(self, company: str, user_id: str, status: str | None = None, limit: int = 50) -> list[dict]:
        query = select(runs).where(runs.c.company == company, self._visible(user_id))
        if status:
            query = query.where(runs.c.status == status)
        with self.engine.connect() as db:
            return [dict(r) for r in db.execute(query.order_by(runs.c.updated_at.desc()).limit(limit)).mappings()]

    def set_status(self, run_id: str, status: str) -> None:
        with self.engine.begin() as db:
            db.execute(update(runs).where(runs.c.id == run_id).values(status=status, updated_at=_now()))

    @staticmethod
    def _visible(user_id: str):
        return or_(runs.c.user_id == user_id, runs.c.kind == "workflow")

    # Workflows --------------------------------------------------------------
    def workflow_settings(self, company: str) -> dict[str, dict]:
        with self.engine.connect() as db:
            rows = db.execute(select(workflows).where(workflows.c.company == company)).mappings()
            return {r["key"]: dict(r) for r in rows}

    def save_workflow(self, company: str, key: str, enabled: bool, run_at: str, user_id: str) -> None:
        values = dict(enabled=enabled, run_at=run_at, updated_by=user_id, updated_at=_now())
        with self.engine.begin() as db:
            done = db.execute(update(workflows).where(workflows.c.company == company, workflows.c.key == key)
                              .values(**values)).rowcount
            if not done:
                db.execute(insert(workflows).values(company=company, key=key, **values))

    def enabled_workflows(self) -> list[dict]:
        with self.engine.connect() as db:
            return [dict(r) for r in db.execute(select(workflows).where(workflows.c.enabled.is_(True))).mappings()]

    def claim(self, company: str, key: str, today: date) -> bool:
        """Mark today's run as taken; False if it already ran today (so two replicas never both run it)."""
        with self.engine.begin() as db:
            return db.execute(update(workflows).where(
                workflows.c.company == company, workflows.c.key == key,
                or_(workflows.c.last_run_on.is_(None), workflows.c.last_run_on < today))
                .values(last_run_on=today)).rowcount == 1

    def last_runs(self, company: str) -> dict[str, dict]:
        """The newest run of each workflow."""
        with self.engine.connect() as db:
            rows = db.execute(select(runs).where(and_(runs.c.company == company, runs.c.kind == "workflow"))
                              .order_by(runs.c.created_at.desc()).limit(200)).mappings()
            latest: dict[str, dict] = {}
            for row in rows:
                latest.setdefault(row["workflow"], dict(row))
            return latest
