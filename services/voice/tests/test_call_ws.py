"""The /v1/session WebSocket with fake models and a fake agents service."""

import time

import numpy as np
import pytest
from starlette.websockets import WebSocketDisconnect

from app.agent import AgentReply, get_agent_client
from app.main import app

HEADERS = {"X-Internal-Token": "test-token", "Authorization": "Bearer person-token"}


class FakeAgentClient:
    def __init__(self):
        self.asked, self.tokens = [], []

    def partner_names(self, company, token):
        return ["Harbor Foods"]

    def ask(self, company, token, message, thread_id):
        self.asked.append((company, message, thread_id))
        self.tokens.append(token)
        return AgentReply(thread_id="t-9", status="done", answer="Two invoices are overdue.")


@pytest.fixture
def agent(client):
    fake = FakeAgentClient()
    app.dependency_overrides[get_agent_client] = lambda: fake
    return fake


def pcm(seconds):
    return (np.ones(int(16000 * seconds)) * 800).astype("<i2").tobytes()


def receive_until(ws, kind, limit=200):
    seen = []
    for _ in range(limit):
        message = ws.receive()
        if message.get("bytes") is not None:
            seen.append("audio")
            continue
        event = __import__("json").loads(message["text"])
        seen.append(event["type"])
        if event["type"] == kind:
            return event, seen
    raise AssertionError(f"no {kind} in {seen}")


def test_a_whole_turn_over_the_websocket(client, agent, fake, speaker):
    fake.text = "how many invoices are overdue for harbour foods"
    with client.websocket_connect("/v1/session?company=ember&thread_id=abc-1", headers=HEADERS) as ws:
        hello, _ = receive_until(ws, "hello")
        assert hello["agent_name"] == "Wuba" and hello["thread_id"] == "abc-1"
        receive_until(ws, "audio_end")  # the greeting / AI disclosure
        ws.send_json({"type": "auth", "access_token": "fresh-token"})
        ws.send_json({"type": "speech_start"})
        for _ in range(10):
            ws.send_bytes(pcm(0.1))
        ws.send_json({"type": "speech_end"})
        final, _ = receive_until(ws, "final")
        assert final["text"] == "how many invoices are overdue for harbour foods"
        reply, _ = receive_until(ws, "agent")
        assert reply["answer"] == "Two invoices are overdue." and reply["thread_id"] == "t-9"
        _, seen = receive_until(ws, "audio_end")
        assert "audio" in seen
        ws.send_json({"type": "hangup"})
    assert agent.asked == [("ember", "how many invoices are overdue for Harbor Foods", "abc-1")]
    assert agent.tokens == ["fresh-token"]  # the refreshed token was used


@pytest.mark.parametrize("headers,query", [
    ({"Authorization": "Bearer x"}, "company=ember"),                               # no internal token
    ({"X-Internal-Token": "wrong", "Authorization": "Bearer x"}, "company=ember"),  # wrong internal token
    ({"X-Internal-Token": "test-token"}, "company=ember"),                          # no person token
    (HEADERS, "company=Not%20Valid"),                                               # bad company alias
    (HEADERS, "company=ember&thread_id=%27%3Bdrop"),                                # bad thread id
])
def test_only_the_gateway_with_a_person_token_gets_in(client, agent, headers, query):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/v1/session?{query}", headers=headers) as ws:
            ws.receive()


def test_not_ready_models_end_the_call_politely(client, agent, speaker):
    speaker.loaded = False
    with client.websocket_connect("/v1/session?company=ember", headers=HEADERS) as ws:
        event = ws.receive_json()
        assert event["type"] == "error" and event["status"] == 503


def test_oversized_and_junk_frames_are_ignored(client, agent, fake):
    with client.websocket_connect("/v1/session?company=ember", headers=HEADERS) as ws:
        receive_until(ws, "audio_end")
        ws.send_text("not json")
        ws.send_text("x" * 10_000)
        ws.send_json({"type": "unknown"})
        ws.send_json({"type": "speech_start"})
        ws.send_bytes(b"\x00" * 64_000)  # too big for one frame: dropped
        ws.send_json({"type": "speech_end"})
        time.sleep(0.2)
        ws.send_json({"type": "hangup"})
    assert fake.calls == [] and agent.asked == []
