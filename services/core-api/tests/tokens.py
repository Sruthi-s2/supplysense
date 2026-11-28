"""Test helper: signs tokens the way Keycloak does, with a key made up for the tests.

No Keycloak is needed. The API is pointed at this key instead of Keycloak's public keys.
"""

import time
import uuid

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app.shared.auth import TokenVerifier

ISSUER = "http://localhost:8080/realms/supplysense"
CLIENT = "supplysense-web"

TEST_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)  # an attacker's key


def make_token(user_id: uuid.UUID | None = None, organizations=(), key=TEST_KEY, **overrides) -> str:
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "sub": str(user_id or uuid.uuid4()),
        "azp": CLIENT,
        "iat": now,
        "exp": now + 300,
        "preferred_username": "priya",
        "email": "priya@ember-roasters.example",
        "organization": list(organizations),
        "realm_access": {"roles": []},
    }
    claims.update(overrides)
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test-key"})


def verifier_for_tests() -> TokenVerifier:
    return TokenVerifier(
        issuer=ISSUER,
        allowed_clients=frozenset({CLIENT}),
        key_for_token=lambda token: TEST_KEY.public_key(),
    )


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
