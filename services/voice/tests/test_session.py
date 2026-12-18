"""The session manager with a fake recogniser, speaker and agents: the order of events in a call."""

import asyncio

import numpy as np
import pytest

from app.agent import AgentError, AgentReply
from app.config import Settings
from app.session import VoiceSession
from tests.conftest import FakeSpeaker, FakeTranscriber


class FakeAgent:
    def __init__(self, answer="Harbor Foods has 2 overdue invoices.", approval=None, delay=0.0, error=None):
        self.answer, self.approval, self.delay, self.error = answer, approval, delay, error
        self.asked: list[tuple[str, str | None]] = []

    def partner_names(self, company, token):
        return ["Harbor Foods", "Ember Roasters"]

    def ask(self, company, token, message, thread_id):
        import time

        time.sleep(self.delay)
        self.asked.append((message, thread_id))
        if self.error:
            raise self.error
        return AgentReply(thread_id="t-1", status="waiting" if self.approval else "done",
                          answer=None if self.approval else self.answer, approval=self.approval)


def pcm(seconds: float) -> bytes:
    return (np.ones(int(16000 * seconds)) * 1000).astype("<i2").tobytes()


async def settle():
    for _ in range(50):
        await asyncio.sleep(0.01)


def make(agent=None, speaker=None, text="what is overdue for harbour foods"):
    events: list = []

    async def send(message):
        events.append(message if isinstance(message, dict) else ("audio", len(message)))

    asr = FakeTranscriber()
    asr.text = text
    session = VoiceSession(company="ember", token="tok", send=send, transcriber=asr, speaker=speaker or FakeSpeaker(),
                           agent=agent or FakeAgent(), config=Settings(partial_interval_seconds=0.0))
    return session, events, asr


def types(events):
    return [e["type"] if isinstance(e, dict) else e[0] for e in events]


async def utter(session, seconds=1.0):
    await session.speech_start()
    for _ in range(int(seconds * 10)):
        await session.audio(pcm(0.1))
        await asyncio.sleep(0)
    await session.speech_end()
    await settle()


@pytest.mark.anyio
async def test_call_starts_with_hello_and_the_ai_disclosure():
    speaker = FakeSpeaker()
    session, events, _ = make(speaker=speaker)
    await session.start()
    assert events[0]["type"] == "hello" and events[0]["vad"]["min_silence_ms"] == 900
    assert "I'm Wuba, SupplySense's AI assistant" in speaker.said[0]
    assert session.partner_names == ["Harbor Foods", "Ember Roasters"]
    assert types(events)[-1] == "state" and session.state == "listening"


@pytest.mark.anyio
async def test_a_turn_goes_partial_final_agent_speech():
    agent, speaker = FakeAgent(), FakeSpeaker()
    session, events, asr = make(agent, speaker)
    await session.start()
    events.clear(), speaker.said.clear()
    await utter(session)
    order = types(events)
    assert "partial" in order
    assert order.index("final") < order.index("agent") < order.index("audio_start") < order.index("audio_end")
    # the clear misspelling was corrected without asking, and partner names went to Whisper as hints
    assert agent.asked == [("what is overdue for Harbor Foods", None)]
    assert asr.hints[-1] == ["Harbor Foods", "Ember Roasters"]
    assert speaker.said == ["Harbor Foods has 2 overdue invoices."]
    assert session.thread_id == "t-1"


@pytest.mark.anyio
async def test_unsure_name_is_confirmed_first():
    agent = FakeAgent()
    session, events, asr = make(agent, text="show overdue invoices for hardware frauds")
    await session.start()
    await utter(session)
    assert agent.asked == []  # asked "Did you mean Harbor Foods?" instead
    asr.text = "yes"
    await utter(session)
    assert agent.asked == [("show overdue invoices for Harbor Foods", None)]


@pytest.mark.anyio
async def test_barge_in_stops_speech_at_once():
    class SlowSpeaker(FakeSpeaker):
        def speak(self, text):
            import time

            time.sleep(0.05)
            return super().speak(text)

    agent = FakeAgent(answer=" ".join(f"Sentence {n}." for n in range(20)))
    session, events, _ = make(agent, SlowSpeaker())
    await session.start()
    await session.speech_start(), await session.audio(pcm(1)), await session.speech_end()
    for _ in range(100):
        await asyncio.sleep(0.01)
        if session.state == "speaking":
            break
    await asyncio.sleep(0.12)
    await session.speech_start()  # the person interrupts
    assert "audio_stop" in types(events)
    spoken = types(events).count("audio_start")
    await asyncio.sleep(0.2)
    assert types(events).count("audio_start") == spoken  # nothing more is played
    assert session.state == "listening"
    await session.close()


@pytest.mark.anyio
async def test_approval_is_sent_to_the_screen_and_said_out_loud():
    approval = {"id": "a1", "kind": "send_reminders", "title": "Send reminders",
                "summary": "Send a payment reminder to Harbor Foods for 2 invoices."}
    speaker = FakeSpeaker()
    session, events, _ = make(FakeAgent(approval=approval), speaker)
    await session.start()
    await utter(session)
    agent_event = next(e for e in events if isinstance(e, dict) and e["type"] == "agent")
    assert agent_event["approval"]["id"] == "a1" and agent_event["status"] == "waiting"
    assert "approve or reject it on screen" in " ".join(speaker.said)


@pytest.mark.anyio
async def test_agent_errors_are_spoken_kindly():
    speaker = FakeSpeaker()
    session, events, _ = make(FakeAgent(error=AgentError(409, "There is an action waiting for your approval.")),
                              speaker)
    await session.start()
    await utter(session)
    assert any(isinstance(e, dict) and e["type"] == "error" and e["status"] == 409 for e in events)
    assert speaker.said[-1] == "There is an action waiting for your approval."


@pytest.mark.anyio
async def test_speaking_while_the_agent_thinks_means_the_reply_is_not_spoken():
    speaker = FakeSpeaker()
    session, events, asr = make(FakeAgent(delay=0.2), speaker)
    await session.start()
    speaker.said.clear()
    await session.speech_start(), await session.audio(pcm(1)), await session.speech_end()
    await asyncio.sleep(0.05)
    assert session.state == "thinking"
    asr.text = ""  # the person just said "um" (nothing recognised)
    await utter(session, 0.5)
    await asyncio.sleep(0.3)
    assert any(isinstance(e, dict) and e["type"] == "agent" for e in events)  # shown on screen
    assert speaker.said == []                                                  # but not talked over


@pytest.mark.anyio
async def test_silence_and_clicks_do_nothing():
    agent = FakeAgent()
    session, events, asr = make(agent)
    await session.start()
    await session.speech_start(), await session.audio(pcm(0.1)), await session.speech_end()  # 0.1 s click
    asr.text = ""
    await utter(session)
    assert agent.asked == []
