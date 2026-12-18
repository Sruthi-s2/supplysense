"""The /voice/ws relay with a fake voice service."""

import asyncio
import json

import fakeredis
import httpx2
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import create_app
from app.oidc import Keycloak
import sys

from tests.conftest import SETTINGS, sign_in

ORIGIN = {"Origin": "http://localhost:8000"}


def call_headers(client, origin="http://localhost:8000"):
    """The test client doesn't send cookies on WebSockets by itself, so the session cookie is added here."""
    cookie = next((c.value for c in client.cookies.jar if c.name == "ss_session"), "")
    headers = {"Cookie": f"ss_session={cookie}"}
    return {**headers, "Origin": origin} if origin else headers


class FakeVoice:
    """Plays the voice service end of the WebSocket: records what the gateway sends, answers with a hello."""

    def __init__(self):
        self.url = self.headers = None
        self.sent: list = []
        self.inbox: asyncio.Queue | None = None
        self.closed = False
        self.fail = False

    async def connect(self, url, headers):
        if self.fail:
            raise OSError("voice down")
        self.url, self.headers = url, headers
        self.inbox = asyncio.Queue()
        await self.inbox.put(json.dumps({"type": "hello"}))
        await self.inbox.put(b"\x01\x02")
        return self

    async def send(self, message):
        self.sent.append(message)
        if message == json.dumps({"type": "hangup"}):
            await self.inbox.put(None)

    def __aiter__(self):
        return self

    async def __anext__(self):
        message = await self.inbox.get()
        if message is None:
            raise StopAsyncIteration
        return message

    async def close(self):
        self.closed = True


@pytest.fixture
def voice():
    return FakeVoice()


@pytest.fixture
def redis():
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def client(servers, redis, voice):
    http = httpx2.Client(transport=httpx2.MockTransport(servers.handle))
    # The signing key of the conftest module pytest loaded (importing it again here would make a second key).
    key = sys.modules[type(servers).__module__].KEY
    keycloak = Keycloak(SETTINGS, http, key_for_token=lambda token: key.public_key())
    settings = SETTINGS.model_copy(update={"voice_url": "ws://voice:8000", "voice_internal_token": "voice-secret",
                                           "voice_check_seconds": 1})
    app = create_app(settings, redis, http, keycloak, voice_connect=voice.connect)
    return TestClient(app, base_url="http://localhost:8000", follow_redirects=False)


def test_a_call_is_relayed_with_the_persons_token(client, servers, voice, redis):
    sign_in(client, servers)
    with client.websocket_connect("/voice/ws?company=ember&thread_id=t-1", headers=call_headers(client)) as ws:
        assert ws.receive_json() == {"type": "hello"}
        assert ws.receive_bytes() == b"\x01\x02"
        ws.send_json({"type": "speech_start", "extra": "dropped"})
        ws.send_bytes(b"\x00\x00" * 160)
        ws.send_json({"type": "auth", "access_token": "stolen"})   # a browser may not send tokens
        ws.send_bytes(b"\x00" * 40_000)                             # too big: dropped
        ws.send_json({"type": "hangup"})
    assert voice.url == "ws://voice:8000/v1/session?company=ember&thread_id=t-1"
    assert voice.headers == {"X-Internal-Token": "voice-secret", "Authorization": "Bearer access-1"}
    assert voice.sent == [json.dumps({"type": "speech_start"}), b"\x00\x00" * 160, json.dumps({"type": "hangup"})]
    assert voice.closed
    assert not [k for k in redis.keys() if k.startswith("voice-call:")]  # the one-call lock is released


def test_refused_without_login_or_from_a_foreign_page(client, servers, voice):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/voice/ws?company=ember", headers=ORIGIN) as ws:
            ws.receive()
    sign_in(client, servers)
    for origin in ("https://evil.example", None):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/voice/ws?company=ember", headers=call_headers(client, origin)) as ws:
                ws.receive()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/voice/ws?company=Bad%20Name", headers=call_headers(client)) as ws:
            ws.receive()
    assert voice.url is None  # the voice service was never contacted


def test_one_call_per_login(client, servers, voice):
    sign_in(client, servers)
    with client.websocket_connect("/voice/ws?company=ember", headers=call_headers(client)) as first:
        first.receive_json()
        with client.websocket_connect("/voice/ws?company=ember", headers=call_headers(client)) as second:
            assert second.receive_json()["status"] == 409
        first.send_json({"type": "hangup"})


def test_voice_service_down(client, servers, voice):
    sign_in(client, servers)
    voice.fail = True
    with client.websocket_connect("/voice/ws?company=ember", headers=call_headers(client)) as ws:
        assert ws.receive_json()["status"] == 502


def test_token_is_refreshed_during_the_call_and_logout_ends_it(client, servers, voice, redis):
    servers.access_lifetime = 2  # expires almost at once: the gateway must refresh it during the call
    sign_in(client, servers)
    with client.websocket_connect("/voice/ws?company=ember", headers=call_headers(client)) as ws:
        ws.receive_json(), ws.receive_bytes()
        import time

        time.sleep(1.5)  # the first check (after 1 s) refreshes the token and passes it on
        auth = [json.loads(m) for m in voice.sent if isinstance(m, str) and "auth" in m]
        assert auth and auth[0]["access_token"].startswith("access-") and auth[0]["access_token"] != "access-1"
        for key in redis.keys("session:*"):
            redis.delete(key)  # signed out elsewhere
        event = ws.receive_json()
        assert event["status"] == 401
