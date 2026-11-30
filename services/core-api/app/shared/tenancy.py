"""Tells the database who a request is for, so row-level security can filter rows (ADR 0003).

The values are set for the current transaction only (like SET LOCAL), so they can never leak
into the next request that reuses the same pooled connection.
"""

import uuid

from sqlalchemy import Connection, text


def set_tenant_context(
    connection: Connection,
    *,
    company_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> None:
    """Call at the start of each request's transaction. Must run inside a transaction."""
    connection.execute(
        text("SELECT set_config('app.company_id', :company_id, true), set_config('app.user_id', :user_id, true)"),
        {"company_id": str(company_id) if company_id else "", "user_id": str(user_id) if user_id else ""},
    )


def current_context(connection: Connection) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """The (company, user) currently set on this connection's transaction."""
    row = connection.execute(text("SELECT tenancy.current_company_id(), tenancy.current_user_id()")).one()
    return row[0], row[1]
