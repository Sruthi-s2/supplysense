"""Send the payment reminders that are due today, for every company.

Run once a day by a scheduler (a Kubernetes CronJob in the cloud). Locally:
    docker compose run --rm core-api python -m app.jobs.send_reminders

It uses the restricted core_app account and acts for one company at a time (row-level security), finding the
companies through the public directory. Safe to run more than once a day: a stage is never sent twice.
"""

from datetime import date

from sqlalchemy import select

from app.modules.collections.services import send_due_reminders
from app.modules.companies.models import DirectoryEntry
from app.shared.db import get_engine
from app.shared.tenancy import set_tenant_context


def main() -> None:
    today = date.today()
    with get_engine().connect() as connection:
        companies = connection.execute(select(DirectoryEntry.company_id, DirectoryEntry.name)).all()
    total = 0
    for company_id, name in companies:
        with get_engine().connect() as connection, connection.begin():  # one transaction per company
            set_tenant_context(connection, company_id=company_id)
            sent = send_due_reminders(connection, name, today, created_by=None)
        total += len(sent)
        if sent:
            print(f"{name}: {len(sent)} reminder(s)")
    print(f"Done: {total} reminder(s) for {len(companies)} companies on {today}")


if __name__ == "__main__":
    main()
