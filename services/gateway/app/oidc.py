"""Talking to Keycloak: the login redirect, code exchange, token refresh and ID token check (OAuth 2.0 / OpenID Connect)."""

from __future__ import annotations

import base64
import hashlib
import secrets
from collections.abc import Callable
from urllib.parse import urlencode

import httpx2
import jwt

from app.config import Settings


class LoginFailed(Exception):
    pass


def new_pkce_pair() -> tuple[str, str]:
    """PKCE: a random secret (verifier) kept by the gateway, and its hash (challenge) sent to Keycloak.

    Whoever exchanges the login code must also present the verifier, so a stolen code alone is useless.
    """
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


class Keycloak:
    def __init__(self, settings: Settings, http: httpx2.Client, key_for_token: Callable[[str], object] | None = None):
        self.settings = settings
        self.http = http
        public = settings.keycloak_public_url
        internal = settings.keycloak_internal_url
        self.issuer = public  # what Keycloak writes into every token
        self.authorize_url = f"{public}/protocol/openid-connect/auth"     # browser
        self.logout_url = f"{public}/protocol/openid-connect/logout"      # browser
        self.token_url = f"{internal}/protocol/openid-connect/token"      # gateway to Keycloak
        if key_for_token is None:
            jwks = jwt.PyJWKClient(f"{internal}/protocol/openid-connect/certs", cache_keys=True, lifespan=300, timeout=5)
            key_for_token = lambda token: jwks.get_signing_key_from_jwt(token).key  # noqa: E731
        self.key_for_token = key_for_token

    def login_redirect(self, state: str, nonce: str, code_challenge: str, login_hint: str | None = None) -> str:
        query = {
            "response_type": "code",
            "client_id": self.settings.client_id,
            "redirect_uri": self.settings.callback_url,
            "scope": self.settings.scopes,
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        if login_hint:
            query["login_hint"] = login_hint  # fills in the username on Keycloak's page (the live demo)
        return f"{self.authorize_url}?{urlencode(query)}"

    def logout_redirect(self, id_token: str | None) -> str:
        query = {"client_id": self.settings.client_id, "post_logout_redirect_uri": f"{self.settings.web_app_url}/"}
        if id_token:
            query["id_token_hint"] = id_token
        return f"{self.logout_url}?{urlencode(query)}"

    def exchange_code(self, code: str, code_verifier: str) -> dict:
        return self._token_request({
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.settings.callback_url,
            "code_verifier": code_verifier,
        })

    def refresh(self, refresh_token: str) -> dict:
        return self._token_request({"grant_type": "refresh_token", "refresh_token": refresh_token})

    def verify_id_token(self, id_token: str, nonce: str) -> dict:
        try:
            claims = jwt.decode(
                id_token,
                self.key_for_token(id_token),
                algorithms=["RS256"],
                issuer=self.issuer,
                audience=self.settings.client_id,
                leeway=10,
            )
        except jwt.PyJWTError as error:
            raise LoginFailed(f"ID token rejected: {error}") from error
        if claims.get("nonce") != nonce:
            raise LoginFailed("ID token nonce does not match this login")
        return claims

    def _token_request(self, form: dict) -> dict:
        try:
            response = self.http.post(
                self.token_url,
                data=form,
                auth=(self.settings.client_id, self.settings.client_secret),  # the gateway proves it is supplysense-web
                timeout=10,
            )
        except httpx2.HTTPError as error:
            raise LoginFailed(f"Keycloak not reachable: {error}") from error
        if response.status_code != 200:
            raise LoginFailed(f"Keycloak refused the request ({response.status_code}): {response.text[:200]}")
        return response.json()
