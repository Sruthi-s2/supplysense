"""Partner API keys: created, rotated and revoked by an owner or admin; checked on every partner call.

A key looks like  ssk_<prefix>_<secret>. The prefix is public (it finds the key); only the SHA-256 hash of the whole
key is stored, so a database leak does not leak usable keys. One active key per partner: making a new one revokes
the old (rotation). What a key may do follows what the partner is to us: a customer may send orders, a supplier
invoices, and both may read the status of what they sent.
"""

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import Connection, func, insert, select, text, update

from app.modules.partner_api.models import ApiCall, ApiKey
from app.modules.partner_api.schemas import ApiCallOut, ApiKeyCreate, ApiKeyCreated, ApiKeyOut
from app.modules.partners.public import PartnerSummary, get_partner
from app.shared.auth import CompanyContext
from app.shared.db import get_connection
from app.shared.tenancy import set_tenant_context

MANAGE_ROLES = ("owner", "admin")
KEY_START = "ssk_"
KEY = ApiKey.__table__.c


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def scopes_for(partner: PartnerSummary) -> list[str]:
    return (["orders:write"] if partner.is_customer else []) + (["invoices:write"] if partner.is_supplier else []) + ["read"]


def _out(row) -> dict:
    now = datetime.now(UTC)
    return {**row._mapping, "active": row.revoked_at is None and row.expires_at > now}


# Our people: managing keys ------------------------------------------------------------

def _partner_for_keys(company: CompanyContext, partner_id: uuid.UUID) -> PartnerSummary:
    company.require_role(*MANAGE_ROLES)
    partner = get_partner(company.connection, partner_id)
    if partner is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Partner not found")
    return partner


def list_keys(company: CompanyContext, partner_id: uuid.UUID) -> list[ApiKeyOut]:
    _partner_for_keys(company, partner_id)
    rows = company.connection.execute(
        select(*KEY).where(ApiKey.partner_id == partner_id).order_by(ApiKey.created_at.desc())).all()
    return [ApiKeyOut.model_validate(_out(row)) for row in rows]


def create_key(company: CompanyContext, partner_id: uuid.UUID, data: ApiKeyCreate) -> ApiKeyCreated:
    partner = _partner_for_keys(company, partner_id)
    if not partner.active:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{partner.name} is archived")
    if partner.connected:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"{partner.name} is connected on SupplySense: documents already flow directly")
    db = company.connection
    db.execute(update(ApiKey).where(ApiKey.partner_id == partner_id, ApiKey.revoked_at.is_(None))
               .values(revoked_at=func.now()))  # rotation: the old key stops working now
    prefix = secrets.token_hex(5)
    key = f"{KEY_START}{prefix}_{secrets.token_urlsafe(32)}"
    row = db.execute(insert(ApiKey).values(
        company_id=company.company_id, partner_id=partner_id, prefix=prefix, key_hash=_hash(key),
        scopes=scopes_for(partner), expires_at=datetime.now(UTC) + timedelta(days=data.expires_in_days),
        created_by=company.principal.user_id,
    ).returning(*KEY)).one()
    return ApiKeyCreated.model_validate({**_out(row), "key": key})


def revoke_key(company: CompanyContext, partner_id: uuid.UUID, key_id: uuid.UUID) -> ApiKeyOut:
    _partner_for_keys(company, partner_id)
    row = company.connection.execute(
        update(ApiKey).where(ApiKey.id == key_id, ApiKey.partner_id == partner_id)
        .values(revoked_at=func.coalesce(ApiKey.revoked_at, func.now())).returning(*KEY)
    ).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Key not found")
    return ApiKeyOut.model_validate(_out(row))


def recent_calls(company: CompanyContext, partner_id: uuid.UUID, limit: int) -> list[ApiCallOut]:
    _partner_for_keys(company, partner_id)
    rows = company.connection.execute(
        select(ApiCall.method, ApiCall.path, ApiCall.status_code, ApiCall.created_at)
        .where(ApiCall.partner_id == partner_id).order_by(ApiCall.created_at.desc()).limit(limit)).all()
    return [ApiCallOut.model_validate(dict(row._mapping)) for row in rows]


# The partner's system: checking a key on every call -------------------------------------

@dataclass(frozen=True)
class PartnerCaller:
    company_id: uuid.UUID
    partner_id: uuid.UUID
    key_id: uuid.UUID
    scopes: frozenset[str]
    connection: Connection  # row-level security is set to the key's company

    def require_scope(self, scope: str) -> None:
        if scope not in self.scopes:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"This key may not do that (needs {scope})")


def _refused(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "ApiKey"})


def partner_caller(
    request: Request,
    api_key: str | None = Header(default=None, alias="X-API-Key"),
    connection: Connection = Depends(get_connection),
) -> PartnerCaller:
    if not api_key or not api_key.startswith(KEY_START) or api_key.count("_") < 2:
        raise _refused("Send your SupplySense API key in the X-API-Key header")
    prefix = api_key[len(KEY_START):].split("_", 1)[0]
    found = connection.execute(text("SELECT * FROM partner_api.find_key(:p)"), {"p": prefix}).first()
    if found is None or not hmac.compare_digest(found.key_hash, _hash(api_key)):
        raise _refused("Unknown API key")
    if found.revoked_at is not None:
        raise _refused("This API key was revoked")
    if found.expires_at <= datetime.now(UTC):
        raise _refused("This API key has expired")

    set_tenant_context(connection, company_id=found.company_id)
    connection.execute(update(ApiKey).where(ApiKey.id == found.id).values(last_used_at=func.now()))
    request.state.partner_api = (found.company_id, found.id, found.partner_id)  # for the audit log
    return PartnerCaller(company_id=found.company_id, partner_id=found.partner_id, key_id=found.id,
                         scopes=frozenset(found.scopes), connection=connection)
