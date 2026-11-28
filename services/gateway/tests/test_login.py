"""The login flow: authorization code with PKCE, state and nonce, server-side session."""

import base64
import hashlib
import json
from urllib.parse import parse_qs, urlparse

from tests.conftest import SETTINGS, sign_in


def test_login_sends_the_browser_to_keycloak_with_pkce(client, redis):
    response = client.get("/auth/login")
    assert response.status_code == 302
    target = urlparse(response.headers["location"])
    assert f"{target.scheme}://{target.netloc}{target.path}" == \
        "http://localhost:8080/realms/supplysense/protocol/openid-connect/auth"
    query = {k: v[0] for k, v in parse_qs(target.query).items()}
    assert query["client_id"] == "supplysense-web"
    assert query["redirect_uri"] == "http://localhost:8000/auth/callback"
    assert query["scope"] == "openid profile email organization:*"
    assert query["code_challenge_method"] == "S256"

    saved = json.loads(redis.get(f"login:{query['state']}"))
    expected = base64.urlsafe_b64encode(hashlib.sha256(saved["verifier"].encode()).digest()).rstrip(b"=").decode()
    assert query["code_challenge"] == expected  # Keycloak gets only the hash; the verifier stays here


def test_callback_creates_a_session_cookie_and_keeps_tokens_off_the_browser(client, servers, redis):
    response = sign_in(client, servers, next_path="/invoices")
    assert response.status_code == 302
    assert response.headers["location"] == "http://localhost:8000/invoices"

    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{SETTINGS.cookie_name}=")
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert "access-" not in cookie  # the cookie holds only a random session id

    exchange = servers.token_requests[0]
    assert exchange["grant_type"] == "authorization_code" and exchange["code_verifier"]
    assert exchange["authorization"].startswith("Basic ")  # client secret sent to Keycloak only
    session_id = cookie.split(";")[0].split("=", 1)[1]
    assert json.loads(redis.get(f"session:{session_id}"))["access_token"] == "access-1"


def test_a_login_callback_works_only_once(client, servers):
    started = client.get("/auth/login")
    query = parse_qs(urlparse(started.headers["location"]).query)
    servers.nonce_for_code["code-1"] = query["nonce"][0]
    params = {"state": query["state"][0], "code": "code-1"}
    assert client.get("/auth/callback", params=params).status_code == 302
    assert client.get("/auth/callback", params=params).status_code == 400  # replay refused


def test_unknown_state_is_refused(client):
    assert client.get("/auth/callback", params={"state": "made-up", "code": "x"}).status_code == 400


def test_wrong_nonce_is_refused(client, servers):
    started = client.get("/auth/login")
    query = parse_qs(urlparse(started.headers["location"]).query)
    servers.nonce_for_code["code-1"] = "someone-elses-nonce"
    response = client.get("/auth/callback", params={"state": query["state"][0], "code": "code-1"})
    assert response.status_code == 400


def test_only_our_own_pages_are_allowed_after_login(client, servers):
    for evil in ("//evil.example", "https://evil.example", "/\\evil.example"):
        assert sign_in(client, servers, next_path=evil).headers["location"] == "http://localhost:8000/"


def test_session_status(client, servers):
    assert client.get("/auth/session").json() == {"authenticated": False}
    sign_in(client, servers)
    assert client.get("/auth/session").json() == {"authenticated": True}


def test_logout_ends_the_session(signed_in, redis):
    response = signed_in.post("/auth/logout", headers={"Origin": "http://localhost:8000"})
    assert response.status_code == 200
    assert response.json()["logout_url"].startswith(
        "http://localhost:8080/realms/supplysense/protocol/openid-connect/logout?")
    assert "id_token_hint=" in response.json()["logout_url"]
    assert not redis.keys("session:*")


def test_logout_from_another_site_is_refused(signed_in):
    assert signed_in.post("/auth/logout", headers={"Origin": "https://evil.example"}).status_code == 403
