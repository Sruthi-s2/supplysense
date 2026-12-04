"""Create demo companies (organizations) and users in the local SupplySense realm.

DEVELOPMENT ONLY. Never run against a shared or cloud environment.

What it creates
- Organizations: Ember Roasters, Corner Cup Cafes
- Users: priya and leo (Ember), maya (Corner Cup), dana (both), sam (platform admin)
- Client supplysense-dev-cli: a development-only login client used by show_token.py
- Client supplysense-web: sets its secret (GATEWAY_CLIENT_SECRET from .env) for the gateway
- Both clients: only the platform-admin realm role may appear in their tokens (no "full scope")

Business roles per company (owner, AR, AP, ...) are NOT stored in Keycloak (ADR 0003);
they will live in the SupplySense database. They are printed here only for reference.

Safe to run more than once: anything that already exists is left as it is.

Usage (from the repository root, with the local stack running):
    python scripts/dev/seed_keycloak.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import requests

KEYCLOAK_URL = "http://localhost:8080"
REALM = "supplysense"
ENV_FILE = Path(__file__).resolve().parents[2] / "deploy" / "local" / ".env"

# Development-only client that accepts a username and password directly (password grant).
# This login style is not safe for production and must never exist in a cloud realm.
DEV_CLIENT = {
    "clientId": "supplysense-dev-cli",
    "name": "SupplySense dev CLI (development only)",
    "enabled": True,
    "protocol": "openid-connect",
    "publicClient": True,
    "standardFlowEnabled": False,
    "directAccessGrantsEnabled": True,
    "implicitFlowEnabled": False,
    "serviceAccountsEnabled": False,
    "fullScopeAllowed": False,
    "defaultClientScopes": ["web-origins", "acr", "basic", "profile", "email", "roles", "organization"],
}

ORGANIZATIONS = [
    {"alias": "ember-roasters", "name": "Ember Roasters", "domain": "ember-roasters.example"},
    {"alias": "corner-cup", "name": "Corner Cup Cafes", "domain": "corner-cup.example"},
]

# username, first name, last name, email, organizations, reference roles, platform admin?
USERS = [
    ("priya", "Priya", "Shah", "priya@ember-roasters.example", ["ember-roasters"], "Ember: owner", False),
    ("leo", "Leo", "Martin", "leo@ember-roasters.example", ["ember-roasters"], "Ember: accounts receivable, buyer", False),
    ("maya", "Maya", "Lopez", "maya@corner-cup.example", ["corner-cup"], "Corner Cup: accounts payable", False),
    ("dana", "Dana", "Reed", "dana@books-by-dana.example", ["ember-roasters", "corner-cup"],
     "Ember: accounts receivable, Corner Cup: accounts payable", False),
    ("sam", "Sam", "Okafor", "sam@supplysense.example", [], "SupplySense platform admin", True),
    # One person per single role at Ember, to show what each role sees (demo day).
    ("omar", "Omar", "Ali", "omar@ember-roasters.example", ["ember-roasters"], "Ember: admin", False),
    ("ava", "Ava", "Chen", "ava@ember-roasters.example", ["ember-roasters"], "Ember: accounts receivable only", False),
    ("sofia", "Sofia", "Diaz", "sofia@ember-roasters.example", ["ember-roasters"], "Ember: sales only", False),
    ("ben", "Ben", "Carter", "ben@ember-roasters.example", ["ember-roasters"], "Ember: buyer only", False),
    ("nina", "Nina", "Patel", "nina@ember-roasters.example", ["ember-roasters"], "Ember: accounts payable only", False),
]


CORE_API_CLIENT = {
    "clientId": "supplysense-core-api",
    "name": "SupplySense core API (invitations)",
    "enabled": True,
    "publicClient": False,
    "serviceAccountsEnabled": True,  # client credentials: the API signs in as itself, no person involved
    "standardFlowEnabled": False,
    "directAccessGrantsEnabled": False,
    "clientAuthenticatorType": "client-secret",
}
# Admin API permissions of that service account: users (create, find, email) and organizations (add members).
# Keycloak manages organizations under the realm permission, so manage-realm is needed for that one call.
CORE_API_PERMISSIONS = ["view-users", "query-users", "manage-users", "view-realm", "manage-realm"]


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


def check_password_policy(password: str) -> None:
    """Match the realm policy: 12+ characters, upper case, lower case, digit."""
    problems = []
    if len(password) < 12:
        problems.append("at least 12 characters")
    if not re.search(r"[A-Z]", password):
        problems.append("an upper-case letter")
    if not re.search(r"[a-z]", password):
        problems.append("a lower-case letter")
    if not re.search(r"[0-9]", password):
        problems.append("a digit")
    if problems:
        sys.exit("SEED_USER_PASSWORD needs " + ", ".join(problems) + ".")


def admin_token(username: str, password: str) -> str:
    """Log in to the master realm's admin CLI client and return an access token."""
    response = requests.post(
        f"{KEYCLOAK_URL}/realms/master/protocol/openid-connect/token",
        data={"grant_type": "password", "client_id": "admin-cli", "username": username, "password": password},
        timeout=10,
    )
    if response.status_code != 200:
        sys.exit(f"Admin login failed ({response.status_code}). Check KEYCLOAK_ADMIN and KEYCLOAK_ADMIN_PASSWORD in .env.")
    return response.json()["access_token"]


class Admin:
    """Small wrapper around the Keycloak Admin REST API for the SupplySense realm."""

    def __init__(self, token: str) -> None:
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {token}"
        self.base = f"{KEYCLOAK_URL}/admin/realms/{REALM}"

    def get(self, path: str, **params):
        response = self.session.get(self.base + path, params=params, timeout=10)
        response.raise_for_status()
        return response.json()

    def post(self, path: str, **kwargs) -> requests.Response:
        return self.session.post(self.base + path, timeout=10, **kwargs)

    # Organizations -------------------------------------------------------
    def find_organization(self, alias: str) -> dict | None:
        for org in self.get("/organizations", search=alias):
            if org.get("alias") == alias:
                return org
        return None

    def ensure_organization(self, alias: str, name: str, domain: str) -> str:
        org = self.find_organization(alias)
        if org:
            print(f"  = organization {name} already exists")
            return org["id"]
        response = self.post("/organizations", json={
            "name": name,
            "alias": alias,
            "enabled": True,
            "domains": [{"name": domain, "verified": False}],
        })
        if response.status_code not in (201, 204):
            sys.exit(f"Could not create organization {name}: {response.status_code} {response.text}")
        print(f"  + organization {name}")
        return self.find_organization(alias)["id"]

    # Users ----------------------------------------------------------------
    def find_user(self, username: str) -> dict | None:
        users = self.get("/users", username=username, exact="true")
        return users[0] if users else None

    def ensure_user(self, username: str, first: str, last: str, email: str, password: str) -> str:
        user = self.find_user(username)
        if user:
            print(f"  = user {username} already exists")
            return user["id"]
        response = self.post("/users", json={
            "username": username,
            "firstName": first,
            "lastName": last,
            "email": email,
            "emailVerified": True,
            "enabled": True,
            # Not temporary: demo users must be able to log in straight away in development.
            "credentials": [{"type": "password", "value": password, "temporary": False}],
        })
        if response.status_code != 201:
            sys.exit(f"Could not create user {username}: {response.status_code} {response.text}")
        print(f"  + user {username}")
        return self.find_user(username)["id"]

    def ensure_member(self, org_id: str, org_name: str, user_id: str, username: str) -> None:
        members = self.get(f"/organizations/{org_id}/members")
        if any(member.get("id") == user_id for member in members):
            print(f"  = {username} is already a member of {org_name}")
            return
        # This endpoint expects the plain user id as the body, sent as application/json.
        response = self.post(f"/organizations/{org_id}/members", data=user_id,
                             headers={"Content-Type": "application/json"})
        if response.status_code not in (201, 204):
            sys.exit(f"Could not add {username} to {org_name}: {response.status_code} {response.text}")
        print(f"  + {username} joined {org_name}")

    # Clients --------------------------------------------------------------
    def ensure_client(self, client: dict) -> None:
        existing = self.get("/clients", clientId=client["clientId"])
        if existing:
            print(f"  = client {client['clientId']} already exists")
            return
        response = self.post("/clients", json=client)
        if response.status_code != 201:
            sys.exit(f"Could not create client {client['clientId']}: {response.status_code} {response.text}")
        print(f"  + client {client['clientId']} (development only)")

    def find_client(self, client_id: str) -> dict:
        found = self.get("/clients", clientId=client_id)
        if not found:
            sys.exit(f"Client {client_id} not found in the realm.")
        return found[0]

    def ensure_client_settings(self, client_id: str, **settings) -> None:
        """Update settings of an existing client (the realm file is only imported into a new realm)."""
        client = self.find_client(client_id)
        changed = {key: value for key, value in settings.items() if client.get(key) != value}
        if not changed:
            print(f"  = client {client_id} settings already up to date")
            return
        response = self.session.put(f"{self.base}/clients/{client['id']}", json={**client, **changed}, timeout=10)
        if response.status_code != 204:
            sys.exit(f"Could not update client {client_id}: {response.status_code} {response.text}")
        print(f"  ~ client {client_id} updated: {', '.join(sorted(changed))}")

    def ensure_client_secret(self, client_id: str, secret: str) -> None:
        client = self.find_client(client_id)
        current = self.get(f"/clients/{client['id']}/client-secret").get("value")
        if current == secret:
            print(f"  = client {client_id} secret already set")
            return
        response = self.session.put(f"{self.base}/clients/{client['id']}", json={**client, "secret": secret}, timeout=10)
        if response.status_code != 204:
            sys.exit(f"Could not set the secret of {client_id}: {response.status_code} {response.text}")
        print(f"  + client {client_id} secret set from .env")

    def ensure_client_realm_role_scope(self, client_id: str, role_name: str) -> None:
        """Allow a realm role to appear in this client's tokens (needed once full scope is off)."""
        client = self.find_client(client_id)
        mapped = self.get(f"/clients/{client['id']}/scope-mappings/realm")
        if any(role["name"] == role_name for role in mapped):
            print(f"  = {role_name} already allowed in {client_id} tokens")
            return
        role = self.get(f"/roles/{role_name}")
        response = self.post(f"/clients/{client['id']}/scope-mappings/realm", json=[role])
        if response.status_code != 204:
            sys.exit(f"Could not allow {role_name} in {client_id} tokens: {response.status_code} {response.text}")
        print(f"  + {role_name} allowed in {client_id} tokens")

    def ensure_service_account_roles(self, client_id: str, roles: list[str]) -> None:
        """Give a client's service account roles of the realm-management client (admin API permissions)."""
        client = self.find_client(client_id)
        account = self.get(f"/clients/{client['id']}/service-account-user")
        management = self.find_client("realm-management")
        assigned = {r["name"] for r in self.get(f"/users/{account['id']}/role-mappings/clients/{management['id']}")}
        missing = [self.get(f"/clients/{management['id']}/roles/{name}") for name in roles if name not in assigned]
        if not missing:
            print(f"  = {client_id} service account already has its permissions")
            return
        response = self.post(f"/users/{account['id']}/role-mappings/clients/{management['id']}", json=missing)
        if response.status_code != 204:
            sys.exit(f"Could not give {client_id} its permissions: {response.status_code} {response.text}")
        print(f"  + {client_id} may now: {', '.join(r['name'] for r in missing)}")

    def ensure_realm_role(self, user_id: str, username: str, role_name: str) -> None:
        assigned = self.get(f"/users/{user_id}/role-mappings/realm")
        if any(role["name"] == role_name for role in assigned):
            print(f"  = {username} already has role {role_name}")
            return
        role = self.get(f"/roles/{role_name}")
        response = self.post(f"/users/{user_id}/role-mappings/realm", json=[role])
        if response.status_code != 204:
            sys.exit(f"Could not give {username} role {role_name}: {response.status_code} {response.text}")
        print(f"  + {username} given role {role_name}")


def main() -> None:
    env = read_env(ENV_FILE)
    seed_password = env.get("SEED_USER_PASSWORD")
    if not seed_password:
        sys.exit("Add SEED_USER_PASSWORD to deploy/local/.env (see .env.example).")
    check_password_policy(seed_password)

    try:
        token = admin_token(env["KEYCLOAK_ADMIN"], env["KEYCLOAK_ADMIN_PASSWORD"])
    except requests.ConnectionError:
        sys.exit("Cannot reach Keycloak at http://localhost:8080. Is the local stack running?")
    admin = Admin(token)

    print("Organizations")
    org_ids = {}
    names = {}
    for org in ORGANIZATIONS:
        org_ids[org["alias"]] = admin.ensure_organization(org["alias"], org["name"], org["domain"])
        names[org["alias"]] = org["name"]

    print("Users and memberships")
    for username, first, last, email, orgs, _roles, is_platform_admin in USERS:
        user_id = admin.ensure_user(username, first, last, email, seed_password)
        for alias in orgs:
            admin.ensure_member(org_ids[alias], names[alias], user_id, username)
        if is_platform_admin:
            admin.ensure_realm_role(user_id, username, "platform-admin")

    print("Development client")
    admin.ensure_client(DEV_CLIENT)

    # "Full scope" would put every realm role into tokens; Keycloak 26.8 deprecates it. Allow only platform-admin.
    print("Client token settings")
    for client_id in (DEV_CLIENT["clientId"], "supplysense-web"):
        admin.ensure_client_settings(client_id, fullScopeAllowed=False)
        admin.ensure_client_realm_role_scope(client_id, "platform-admin")
    admin.ensure_client_settings(
        "supplysense-web",
        redirectUris=["http://localhost:8000/auth/callback"],
        webOrigins=["http://localhost:8000"],
    )
    # The core API's own service account, used only to invite new people (create their sign-in, add them to the
    # company's organization, email them a link to choose a password).
    print("Core API service account (invitations)")
    admin.ensure_client(CORE_API_CLIENT)
    core_secret = env.get("CORE_API_KEYCLOAK_CLIENT_SECRET")
    if core_secret:
        admin.ensure_client_secret(CORE_API_CLIENT["clientId"], core_secret)
        admin.ensure_service_account_roles(CORE_API_CLIENT["clientId"], CORE_API_PERMISSIONS)
    else:
        print("  ! CORE_API_KEYCLOAK_CLIENT_SECRET missing in .env: inviting people is turned off")

    gateway_secret = env.get("GATEWAY_CLIENT_SECRET")
    if gateway_secret:
        admin.ensure_client_secret("supplysense-web", gateway_secret)
    else:
        print("  ! GATEWAY_CLIENT_SECRET missing in .env: the gateway cannot log anyone in")

    print("\nDemo users (password: SEED_USER_PASSWORD from .env)")
    for username, _first, _last, email, _orgs, roles, _is_admin in USERS:
        print(f"  {username:<6} {email:<32} {roles}")


if __name__ == "__main__":
    main()
