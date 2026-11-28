"""Log in as demo users and print what is inside their access tokens.

DEVELOPMENT ONLY. Uses the supplysense-dev-cli client (created by seed_keycloak.py),
which accepts a username and password directly. Real users never log in this way:
the web app uses the browser login page (authorization code flow with PKCE).

What to look for
- organization: the companies this person belongs to (one for priya, two for dana)
- realm roles:  platform-admin appears only for sam
- expires in:   access tokens are short-lived (5 minutes in the local realm)

This script only DECODES the token so you can read it. It does not check the
signature. Real services must verify every token with Keycloak's public keys (JWKS)
before trusting anything inside it.

Usage (from the repository root, with the local stack running and seed_keycloak.py run once):
    python scripts/dev/show_token.py              # priya and dana
    python scripts/dev/show_token.py sam leo      # any demo users
"""

from __future__ import annotations

import base64
import json
import sys
import time
from pathlib import Path

import requests

KEYCLOAK_URL = "http://localhost:8080"
REALM = "supplysense"
CLIENT_ID = "supplysense-dev-cli"
TOKEN_URL = f"{KEYCLOAK_URL}/realms/{REALM}/protocol/openid-connect/token"
ENV_FILE = Path(__file__).resolve().parents[2] / "deploy" / "local" / ".env"
DEFAULT_USERS = ["priya", "dana"]


def read_env(path: Path) -> dict[str, str]:
    """Read KEY=VALUE lines from the local .env file."""
    if not path.exists():
        sys.exit(f"Missing {path}. Copy .env.example to .env first.")
    values: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("'\"")
    return values


def log_in(username: str, password: str) -> str:
    """Ask Keycloak for tokens using the dev-only password grant. Returns the access token."""
    try:
        response = requests.post(
            TOKEN_URL,
            data={
                "grant_type": "password",
                "client_id": CLIENT_ID,
                "username": username,
                "password": password,
                # "organization:*" asks for all of the person's organizations. Plain "organization"
                # leaves the claim out for people in more than one (Keycloak behaviour).
                "scope": "openid organization:*",
            },
            timeout=10,
        )
    except requests.ConnectionError:
        sys.exit(f"Cannot reach Keycloak at {KEYCLOAK_URL}. Is the local stack running?")
    if response.status_code != 200:
        hint = ""
        if "unauthorized_client" in response.text or "Client not found" in response.text:
            hint = "\n  Hint: run scripts/dev/seed_keycloak.py first to create the dev client."
        sys.exit(f"Login failed for {username}: {response.status_code} {response.text}{hint}")
    return response.json()["access_token"]


def decode_payload(token: str) -> dict:
    """A JWT is header.payload.signature, each part base64url-encoded. Read the middle part."""
    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)  # base64 needs padding to a multiple of 4
    return json.loads(base64.urlsafe_b64decode(payload))


def show(username: str, claims: dict) -> None:
    realm_roles = claims.get("realm_access", {}).get("roles", [])
    # Keycloak adds its own default roles; hide them so the interesting ones stand out.
    realm_roles = [r for r in realm_roles if not r.startswith("default-roles-")
                   and r not in ("offline_access", "uma_authorization")]
    seconds_left = int(claims.get("exp", 0) - time.time())

    print(f"\n=== {username} ===")
    print(f"  issuer (iss)         {claims.get('iss')}")
    print(f"  user id (sub)        {claims.get('sub')}")
    print(f"  username             {claims.get('preferred_username')}")
    print(f"  email                {claims.get('email')}")
    print(f"  organization         {claims.get('organization', '(missing)')}")
    print(f"  realm roles          {realm_roles or '(none)'}")
    print(f"  issued to (azp)      {claims.get('azp')}")
    print(f"  expires in           {seconds_left} seconds")
    if "organization" not in claims:
        print("  Note: no organization claim. Check that the dev client has the 'organization' scope.")


def main() -> None:
    env = read_env(ENV_FILE)
    password = env.get("SEED_USER_PASSWORD")
    if not password:
        sys.exit("Add SEED_USER_PASSWORD to deploy/local/.env (see .env.example).")

    usernames = sys.argv[1:] or DEFAULT_USERS
    for username in usernames:
        token = log_in(username, password)
        show(username, decode_payload(token))

    print("\nReminder: decoded only, not verified. Services must verify the signature (JWKS).")


if __name__ == "__main__":
    main()
