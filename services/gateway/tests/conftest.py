"""A fake Keycloak and a fake core API, so the gateway can be tested without either running."""

import json
import time
import uuid
from urllib.parse import parse_qs, urlparse

import fakeredis
import httpx2
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.oidc import Keycloak

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
SETTINGS = Settings(
    public_url="http://localhost:8000",
    web_app_url="http://localhost:8000",
    keycloak_public_url="http://localhost:8080/realms/supplysense",
    keycloak_internal_url="http://keycloak:8080/realms/supplysense",
    client_secret="test-secret",
    core_api_url="http://core-api:8000",
    agents_url="http://agents:8000",
    web_url="http://web:80",
    extra_origins="http://localhost:5173",
)


class FakeServers:
    """Plays Keycloak's token endpoint and the core API. Records what the gateway sent."""

    def __init__(self):
        self.nonce_for_code: dict[str, str] = {}
        self.token_requests: list[dict] = []
        self.api_requests: list[httpx2.Request] = []
        self.web_requests: list[httpx2.Request] = []
        self.agents_requests: list[httpx2.Request] = []
        self.refresh_works = True
        self.access_lifetime = 300

    def id_token(self, nonce: str) -> str:
        now = int(time.time())
        return jwt.encode({"iss": SETTINGS.keycloak_public_url, "aud": SETTINGS.client_id, "sub": str(uuid.uuid4()),
                           "iat": now, "exp": now + 300, "nonce": nonce}, KEY, algorithm="RS256")

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/protocol/openid-connect/token"):
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            self.token_requests.append({**form, "authorization": request.headers.get("authorization")})
            if form["grant_type"] == "refresh_token" and not self.refresh_works:
                return httpx2.Response(400, json={"error": "invalid_grant"})
            nonce = self.nonce_for_code.get(form.get("code"), "")
            return httpx2.Response(200, json={
                "access_token": f"access-{len(self.token_requests)}",
                "refresh_token": "refresh-1",
                "id_token": self.id_token(nonce),
                "expires_in": self.access_lifetime,
            })
        if request.url.host == "web":
            self.web_requests.append(request)
            return httpx2.Response(200, text="<!doctype html><title>SupplySense</title>",
                                   headers={"content-type": "text/html", "content-security-policy": "default-src 'self'",
                                            "server": "nginx"})
        if request.url.host == "agents":
            self.agents_requests.append(request)
            return httpx2.Response(200, json={"answer": "hello", "path": request.url.path})
        if request.url.host == "core-api":
            self.api_requests.append(request)
            return httpx2.Response(200, json={"path": request.url.path, "query": request.url.query.decode()})
        return httpx2.Response(404)


@pytest.fixture
def servers():
    return FakeServers()


@pytest.fixture
def redis():
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def client(servers, redis):
    http = httpx2.Client(transport=httpx2.MockTransport(servers.handle))
    keycloak = Keycloak(SETTINGS, http, key_for_token=lambda token: KEY.public_key())
    app = create_app(SETTINGS, redis, http, keycloak)
    return TestClient(app, base_url="http://localhost:8000", follow_redirects=False)


def sign_in(client, servers, next_path="/"):
    """Runs the whole login: /auth/login, (Keycloak login page), /auth/callback. Returns the callback response."""
    started = client.get("/auth/login", params={"next": next_path})
    query = parse_qs(urlparse(started.headers["location"]).query)
    servers.nonce_for_code["code-1"] = query["nonce"][0]
    return client.get("/auth/callback", params={"state": query["state"][0], "code": "code-1"})


@pytest.fixture
def signed_in(client, servers):
    response = sign_in(client, servers)
    assert response.status_code == 302, response.text
    return client
