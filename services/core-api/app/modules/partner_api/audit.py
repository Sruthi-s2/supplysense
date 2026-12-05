"""Audit log of the partner API: one row per call made with a valid key, whatever its outcome.

Written after the answer, in its own short transaction, so a refused call (which rolls back) is still recorded.
A failure here is logged and never changes the answer the partner got.
"""

import logging
import uuid
from contextlib import AbstractContextManager

from sqlalchemy import Connection, insert

from app.modules.partner_api.models import ApiCall
from app.shared.db import get_engine
from app.shared.tenancy import set_tenant_context

log = logging.getLogger(__name__)


def _open() -> AbstractContextManager[Connection]:
    return get_engine().begin()


def record(company_id: uuid.UUID, key_id: uuid.UUID, partner_id: uuid.UUID, method: str, path: str,
           status_code: int, idempotency_key: str | None) -> None:
    try:
        with _open() as connection:
            set_tenant_context(connection, company_id=company_id)
            connection.execute(insert(ApiCall).values(
                company_id=company_id, api_key_id=key_id, partner_id=partner_id, method=method, path=path[:300],
                status_code=status_code, idempotency_key=(idempotency_key or None) and idempotency_key[:100]))
    except Exception:  # noqa: BLE001
        log.warning("Could not record a partner API call", exc_info=True)
