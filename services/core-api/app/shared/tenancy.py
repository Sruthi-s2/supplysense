"""Tells the database who a request is for, so row-level security can filter rows (ADR 0003).

The values are set for the current transaction only (like SET LOCAL), so they can never leak
into the next request that reuses the same pooled connection.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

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


@contextmanager
def on_behalf_of(connection: Connection, company_id: uuid.UUID) -> Iterator[None]:
    """Temporarily act for another company, then restore the caller's context.

    Used only where two companies share a document and one company's action must update the other's copy
    (a connection request, a purchase order sent to a connected supplier). Every use is a marked, reviewed place.
    """
    previous_company, previous_user = current_context(connection)
    set_tenant_context(connection, company_id=company_id, user_id=previous_user)
    try:
        yield
    finally:
        set_tenant_context(connection, company_id=previous_company, user_id=previous_user)
