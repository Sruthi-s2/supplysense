"""The public landing page's two doors: "Request a demo" and the read-only live demo."""

from urllib.parse import parse_qs, urlparse

from app.main import create_app
from fastapi.testclient import TestClient

from tests.conftest import SETTINGS

FORM = {"name": "Ana", "email": "ana@harbour.example", "company_name": "Harbour Foods"}
OURS = {"Origin": "http://localhost:8000"}


def test_a_demo_request_reaches_the_core_api_without_a_token(client, servers):
    response = client.post("/public/demo-requests", json=FORM, headers=OURS)
    assert response.status_code == 200
    sent = servers.api_requests[-1]
    assert sent.url.path == "/public/demo-requests" and "authorization" not in sent.headers


def test_demo_requests_from_other_sites_are_refused(client, servers):
    assert client.post("/public/demo-requests", json=FORM, headers={"Origin": "https://evil.example"}).status_code == 403
    assert not servers.api_requests


def test_one_visitor_cannot_flood_the_form(client, servers):
    codes = [client.post("/public/demo-requests", json=FORM, headers=OURS).status_code for _ in range(7)]
    assert codes == [200] * 5 + [429] * 2


def test_only_the_demo_form_is_public(client, servers):
    assert client.post("/public/anything-else", json={}, headers=OURS).status_code in (404, 405)
    assert not servers.api_requests


def test_the_demo_account_is_hidden_until_it_is_set(client, servers, redis):
    assert client.get("/auth/demo-account").json() == {"available": False}
    import httpx2
    from app.oidc import Keycloak

    settings = SETTINGS.model_copy(update={"demo_password": "Demo-Only-123"})
    http = httpx2.Client(transport=httpx2.MockTransport(servers.handle))
    demo = TestClient(create_app(settings, redis, http, Keycloak(settings, http, key_for_token=lambda t: None)))
    assert demo.get("/auth/demo-account").json() == {"available": True, "username": "demo", "password": "Demo-Only-123"}


def test_login_can_prefill_the_username(client):
    location = client.get("/auth/login", params={"login_hint": "demo"}).headers["location"]
    assert parse_qs(urlparse(location).query)["login_hint"] == ["demo"]
    location = client.get("/auth/login", params={"login_hint": "x\"><script>"}).headers["location"]
    assert "login_hint" not in parse_qs(urlparse(location).query)
