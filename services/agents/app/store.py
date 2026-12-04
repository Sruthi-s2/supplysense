"""The agents' own records (in the agents database, not the business database).

runs:       one conversation or one workflow run: company, who started it, and whether it waits for an approval.
            The messages and the pause itself are kept by LangGraph's checkpointer under the same id.
workflows:  each company's settings for the built-in workflows (on/off, time of day) and when each last ran.
"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (Boolean, Column, Date, DateTime, MetaData, String, Table, Text, and_, create_engine, insert,
                        or_, select, update)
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

intake = Table(
    "intake", metadata,
    Column("id", String(36), primary_key=True),
    Column("company", String(100), nullable=False, index=True),
    Column("kind", String(30), nullable=False),         # sales_order | purchase_order | supplier_invoice
    Column("source", String(10), nullable=False),       # email | upload
    Column("mail_id", String(200), index=True),         # Mailpit message/part, so a mail is read once
    Column("filename", String(200)),
    Column("sender", String(200)),
    Column("subject", String(300)),
    Column("status", String(20), nullable=False),       # pending | approved | rejected | failed
    Column("draft", Text),                              # JSON: what the Document agent read and matched
    Column("result", Text),                             # JSON: what was created on approval
    Column("error", String(500)),
    Column("model", String(50)),
    Column("created_by", String(100)),
    Column("decided_by", String(100)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("decided_at", DateTime(timezone=True)),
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

    # Document inbox -----------------------------------------------------------
    def add_intake(self, company: str, kind: str, source: str, draft: dict | None, user_id: str, *, status="pending",
                   error: str | None = None, model: str | None = None, mail_id: str | None = None,
                   filename: str | None = None, sender: str | None = None, subject: str | None = None) -> str:
        item_id = str(uuid.uuid4())
        with self.engine.begin() as db:
            db.execute(insert(intake).values(
                id=item_id, company=company, kind=kind, source=source, mail_id=mail_id, filename=(filename or "")[:200],
                sender=(sender or "")[:200], subject=(subject or "")[:300], status=status, model=model,
                draft=json.dumps(draft) if draft is not None else None, error=(error or None) and error[:500],
                created_by=user_id, created_at=_now()))
        return item_id

    def mail_seen(self, company: str, mail_id: str) -> bool:
        with self.engine.connect() as db:
            return db.execute(select(intake.c.id).where(intake.c.company == company, intake.c.mail_id == mail_id)
                              ).first() is not None

    def list_intake(self, company: str, kinds: set[str], limit: int = 100) -> list[dict]:
        with self.engine.connect() as db:
            rows = db.execute(select(intake).where(intake.c.company == company, intake.c.kind.in_(kinds))
                              .order_by(intake.c.created_at.desc()).limit(limit)).mappings()
            return [_intake_out(r) for r in rows]

    def intake_item(self, company: str, item_id: str) -> dict | None:
        with self.engine.connect() as db:
            row = db.execute(select(intake).where(intake.c.company == company, intake.c.id == item_id)).mappings().first()
        return _intake_out(row) if row else None

    def decide_intake(self, item_id: str, status: str, user_id: str, result: dict | None = None,
                      error: str | None = None) -> None:
        with self.engine.begin() as db:
            db.execute(update(intake).where(intake.c.id == item_id, intake.c.status.in_(["pending", "approving"])).values(
                status=status, decided_by=user_id, decided_at=_now(), error=(error or None) and error[:500],
                result=json.dumps(result) if result is not None else None))

    def claim_intake(self, item_id: str, back: bool = False, error: str | None = None) -> bool:
        """Take a pending item for approval (so a double click creates nothing twice); back=True returns it."""
        old, new = ("approving", "pending") if back else ("pending", "approving")
        with self.engine.begin() as db:
            return db.execute(update(intake).where(intake.c.id == item_id, intake.c.status == old)
                              .values(status=new, error=(error or None) and error[:500])).rowcount == 1


def _intake_out(row) -> dict:
    item = dict(row)
    item["draft"] = json.loads(item["draft"]) if item.get("draft") else None
    item["result"] = json.loads(item["result"]) if item.get("result") else None
    return item
