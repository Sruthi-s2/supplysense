"""Checks every request: a genuine token, the company in the URL, an active membership (ADR 0001, ADR 0003).

    1. Token is genuine   signed by our Keycloak, not expired, issued to one of our apps   -> else 401
    2. Company in token   the URL's company alias is in the token's "organization" list   -> else 403
    3. Membership         an active membership row in our database, which gives the roles -> else 403
    4. Context            set_tenant_context(company, user) so row-level security filters every query

Endpoints get these checks by asking for a dependency:
    principal: Principal = Depends(current_principal)          checks 1 (for routes without a company)
    company: CompanyContext = Depends(company_context)         checks 1 to 4 (routes under /companies/{company_alias})
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Connection, text

from app.config import settings
from app.shared.db import get_connection
from app.shared.tenancy import set_tenant_context

PLATFORM_ADMIN_ROLE = "platform-admin"
CLOCK_SKEW_SECONDS = 10  # tolerate small clock differences between Keycloak and the API


# Who is asking --------------------------------------------------------------

@dataclass(frozen=True)
class Principal:
    """The signed-in person, taken from a verified token."""

    user_id: uuid.UUID            # Keycloak user id ("sub"), also the id in companies.users
    username: str
    email: str | None
    name: str | None
    organizations: frozenset[str]  # company aliases from Keycloak ("organization" claim)
    realm_roles: frozenset[str]

    @property
    def is_platform_admin(self) -> bool:
        return PLATFORM_ADMIN_ROLE in self.realm_roles

    @classmethod
    def from_claims(cls, claims: dict) -> Principal:
        organizations = claims.get("organization") or []
        if isinstance(organizations, dict):  # Keycloak can also send {"alias": {...details}}
            organizations = list(organizations)
        return cls(
            user_id=uuid.UUID(claims["sub"]),
            username=claims.get("preferred_username", ""),
            email=claims.get("email"),
            name=claims.get("name"),
            organizations=frozenset(organizations),
            realm_roles=frozenset(claims.get("realm_access", {}).get("roles", [])),
        )


@dataclass(frozen=True)
class CompanyContext:
    """A request acting for one company, after all four checks passed."""

    company_id: uuid.UUID
    alias: str
    name: str
    roles: frozenset[str]
    principal: Principal
    connection: Connection  # row-level security is already set on this connection

    def has_role(self, *roles: str) -> bool:
        return bool(self.roles.intersection(roles))

    def require_role(self, *roles: str) -> None:
        """Stop the request with 403 unless the person has one of these roles in this company."""
        if not self.has_role(*roles):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"This needs one of these roles: {', '.join(roles)}")


# Check 1: the token --------------------------------------------------------

class InvalidToken(Exception):
    pass


class TokenVerifier:
    """Verifies Keycloak access tokens with Keycloak's public keys (JWKS)."""

    def __init__(self, issuer: str, allowed_clients: frozenset[str], key_for_token: Callable[[str], object]):
        self.issuer = issuer
        self.allowed_clients = allowed_clients
        self.key_for_token = key_for_token  # finds the public key matching the token's key id ("kid")

    def verify(self, token: str) -> Principal:
        try:
            claims = jwt.decode(
                token,
                self.key_for_token(token),
                algorithms=["RS256"],
                issuer=self.issuer,
                leeway=CLOCK_SKEW_SECONDS,
                options={"require": ["exp", "iat", "iss", "sub"], "verify_aud": False},
            )
        except jwt.PyJWTError as error:
            raise InvalidToken(str(error)) from error
        # Keycloak names the app a token was issued to in "azp". Tokens for other apps are refused.
        if claims.get("azp") not in self.allowed_clients:
            raise InvalidToken(f"token was issued to an app that is not allowed: {claims.get('azp')}")
        return Principal.from_claims(claims)


@lru_cache
def get_token_verifier() -> TokenVerifier:
    # Downloads the public keys once and caches them; refreshes when a token has an unknown key id.
    jwks = jwt.PyJWKClient(settings.keycloak_jwks_url, cache_keys=True, lifespan=300, timeout=5)
    return TokenVerifier(
        issuer=settings.keycloak_issuer,
        allowed_clients=settings.allowed_client_ids,
        key_for_token=lambda token: jwks.get_signing_key_from_jwt(token).key,
    )


_bearer = HTTPBearer(auto_error=False)


def current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    verifier: TokenVerifier = Depends(get_token_verifier),
) -> Principal:
    if credentials is None:
        raise _unauthorized("Missing bearer token")
    try:
        return verifier.verify(credentials.credentials)
    except InvalidToken as error:
        raise _unauthorized(f"Invalid token: {error}") from error
    except jwt.PyJWKClientError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Cannot load Keycloak signing keys") from error


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


# Checks 2 to 4: the company ------------------------------------------------

_MEMBERSHIP_QUERY = text("""
    SELECT c.id, c.name, c.status, array_agg(m.role ORDER BY m.role) AS roles
    FROM companies.companies c
    JOIN companies.memberships m ON m.company_id = c.id
    WHERE c.alias = :alias AND m.user_id = :user_id AND m.status = 'active'
    GROUP BY c.id, c.name, c.status
""")


def company_context(
    company_alias: str,
    principal: Principal = Depends(current_principal),
    connection: Connection = Depends(get_connection),
) -> CompanyContext:
    # Check 2: Keycloak says this person belongs to the company.
    if company_alias not in principal.organizations:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not a member of this company")

    # Check 3: our database agrees, and gives the roles. Only the user is known yet, so
    # row-level security shows just this person's own memberships.
    set_tenant_context(connection, user_id=principal.user_id)
    row = connection.execute(_MEMBERSHIP_QUERY, {"alias": company_alias, "user_id": principal.user_id}).first()
    if row is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You have no active role in this company")
    if row.status != "active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This company is suspended")

    # Check 4: from here on, every query on this connection sees only this company's rows.
    set_tenant_context(connection, company_id=row.id, user_id=principal.user_id)
    return CompanyContext(
        company_id=row.id,
        alias=company_alias,
        name=row.name,
        roles=frozenset(row.roles),
        principal=principal,
        connection=connection,
    )
