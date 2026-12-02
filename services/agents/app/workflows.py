"""Built-in workflows: agent runs that start by themselves at a time of day (or with "Run now").

A workflow run uses the agents' read-only identity (nobody is signed in). When an agent wants to change something,
the run waits in the approvals inbox; the person who approves it makes the change with their own permissions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Workflow:
    key: str
    name: str
    agent: str
    description: str
    instruction: str
    default_time: str


WORKFLOWS = {w.key: w for w in [
    Workflow("morning-collections", "Morning collections", "collections",
             "Ranks overdue customers by days overdue and late-payment risk, and prepares the reminders due today.",
             "Review overdue customer invoices and rank who to chase first by days overdue and late-payment risk. "
             "If payment reminders are due today, prepare sending them.", "08:00"),
    Workflow("matching-exceptions", "Matching exceptions", "payables",
             "Explains each supplier invoice in exception and proposes approving it or raising a dispute.",
             "Review supplier invoices in exception. For each, explain which lines failed and why, and propose the "
             "right next step: approve it (pays only received goods at the agreed price) or raise a dispute.", "09:00"),
    Workflow("low-stock", "Low stock", "procurement",
             "Finds low-stock products and proposes a draft purchase order to restock them.",
             "Find products at or below their reorder level. Check recent purchase orders for who supplied them and "
             "propose a draft purchase order to restock; if no supplier is known, list the products and say so.",
             "07:30"),
    Workflow("new-orders", "New customer orders", "sales",
             "Checks new customer orders against stock and proposes accepting those that can be fulfilled.",
             "Check new sales orders waiting for acceptance. Compare their lines with stock and propose accepting the "
             "orders that can be fulfilled; list the ones that cannot.", "08:30"),
]}


def message_for(workflow: Workflow) -> str:
    return (f"Scheduled workflow \"{workflow.name}\". Nobody is chatting: delegate this to the {workflow.agent} agent "
            f"and finish with a short summary for the team. Task: {workflow.instruction}")


def is_due(run_at: str, last_run_on, now: datetime) -> bool:
    """Due once a day, from its time of day onwards (a run missed while the service was down happens later)."""
    hours, minutes = (int(part) for part in run_at.split(":"))
    return (last_run_on is None or last_run_on < now.date()) and (now.hour, now.minute) >= (hours, minutes)


def valid_time(value: str) -> bool:
    try:
        hours, minutes = (int(part) for part in value.split(":"))
    except ValueError:
        return False
    return len(value) == 5 and 0 <= hours < 24 and 0 <= minutes < 60
