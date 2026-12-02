"""Creating sign-ins for invited people in Keycloak (the login server), with the core API's own service account.

Keycloak keeps everyone's username and password. To invite a brand-new employee the API:
    1. finds or creates their Keycloak user (username = email, no password yet),
    2. adds them to the company's Keycloak organization (so their token names the company),
    3. asks Keycloak to email them a link to choose a password.
The roles themselves are kept in our database (companies.memberships), as for everyone else.

The service account ("supplysense-core-api", client credentials) is created by scripts/dev/seed_keycloak.py and may
manage users and organizations of the SupplySense realm only. Its secret never leaves the server.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from functools import lru_cache

from app.config import settings

log = logging.getLogger(__name__)
TIMEOUT_SECONDS = 10
INVITE_LINK_SECONDS = 3 * 24 * 3600  # the "choose your password" link works for 3 days


class InviteFailed(Exception):
    pass


@dataclass
class KeycloakAdmin:
    base_url: str        # e.g. http://keycloak:8080
    realm: str
    client_id: str
    client_secret: str
    web_client_id: str   # where the person lands after choosing a password
    app_url: str

    def _token(self) -> str:
        body = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": self.client_id,
                                       "client_secret": self.client_secret}).encode()
        data = self._send(f"{self.base_url}/realms/{self.realm}/protocol/openid-connect/token", "POST", body,
                          {"Content-Type": "application/x-www-form-urlencoded"}, token=None)[1]
        return json.loads(data)["access_token"]

    def _send(self, url: str, method: str, body: bytes | None, headers: dict, token: str | None):
        if token:
            headers = {**headers, "Authorization": f"Bearer {token}"}
        request = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return response, response.read()
        except urllib.error.HTTPError as error:
            if error.code == 409:  # already exists / already a member: fine for an invite
                return error, b""
            raise InviteFailed(f"Keycloak said {error.code}: {error.read()[:200]!r}") from error
        except OSError as error:
            raise InviteFailed(f"Keycloak not reachable: {error}") from error

    def _admin(self, token: str, method: str, path: str, payload=None, params: dict | None = None):
        url = f"{self.base_url}/admin/realms/{self.realm}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        body = json.dumps(payload).encode() if payload is not None else None
        return self._send(url, method, body, {"Content-Type": "application/json"}, token)

    def invite(self, organization_alias: str, email: str, first_name: str, last_name: str) -> tuple[str, bool]:
        """Returns (Keycloak user id, True if a new sign-in was created and an email sent)."""
        token = self._token()
        _, data = self._admin(token, "GET", "/users", params={"email": email, "exact": "true"})
        found = json.loads(data or b"[]")
        created = not found
        if created:
            response, _ = self._admin(token, "POST", "/users", {
                "username": email, "email": email, "firstName": first_name, "lastName": last_name,
                "enabled": True, "emailVerified": False, "requiredActions": ["UPDATE_PASSWORD"]})
            user_id = response.headers["Location"].rsplit("/", 1)[1]
        else:
            user_id = found[0]["id"]
        _, data = self._admin(token, "GET", "/organizations", params={"search": organization_alias, "exact": "true"})
        organization = next((o for o in json.loads(data or b"[]") if o.get("alias") == organization_alias), None)
        if organization is None:
            raise InviteFailed(f"No Keycloak organization {organization_alias}")
        # This endpoint takes the plain user id (a JSON string) as its body.
        self._send(f"{self.base_url}/admin/realms/{self.realm}/organizations/{organization['id']}/members", "POST",
                   json.dumps(user_id).encode(), {"Content-Type": "application/json"}, token)
        if created:
            # After choosing a password Keycloak shows "your account has been updated"; the person then signs in at
            # the app as usual (a return link would have to be on the web client's list of allowed addresses).
            self._admin(token, "PUT", f"/users/{user_id}/execute-actions-email", ["UPDATE_PASSWORD"],
                        params={"lifespan": INVITE_LINK_SECONDS})
        return user_id, created


@lru_cache
def get_keycloak_admin() -> KeycloakAdmin | None:
    """None when invitations are not set up (no service-account secret)."""
    if not settings.keycloak_admin_client_secret:
        return None
    return KeycloakAdmin(settings.keycloak_admin_url.rstrip("/"), settings.keycloak_realm,
                         settings.keycloak_admin_client_id, settings.keycloak_admin_client_secret,
                         "supplysense-web", settings.public_url.rstrip("/"))
