"""One live voice call: the session manager.

It sits between the browser and the existing agents. The browser does voice activity detection (VAD) and sends three
kinds of events; the session answers with text events and speech audio:

    browser -> session                     session -> browser
    speech_start                           {"type": "hello", "vad": {...}}          once, when the call starts
    audio (16 kHz 16-bit PCM bytes)        {"type": "state", "state": "listening" | "thinking" | "speaking"}
    speech_end                             {"type": "partial", "text": ...}         while the person is speaking
                                           {"type": "final", "text": ..., "confidence": ...}
                                           {"type": "agent", "answer": ..., "approval": ..., "thread_id": ...}
                                           {"type": "audio_start", "sample_rate": 24000} + audio bytes per sentence
                                           {"type": "audio_stop"}   stop playing at once (barge-in)
                                           {"type": "audio_end"}    the reply is fully spoken

How a turn goes: speech_start -> audio (partial text every ~0.6 s by re-transcribing the growing audio, because
faster-whisper is not a true streaming recogniser) -> speech_end -> final text (accurate settings) -> company names
checked against the partner list (asks "Did you mean ...?" when unsure) -> the same agents as the chat (POST /runs with
the person's token) -> the answer spoken sentence by sentence.

Barge-in: if the person starts speaking while the assistant talks, speech stops at once (audio_stop) and the new
utterance is handled. If they speak while the agent is still thinking, that reply is shown on screen but not spoken.

The transport (main.py's /v1/session WebSocket, reached only through the gateway's /voice/ws) calls start /
speech_start / audio / speech_end / close, and set_token when the gateway has refreshed the person's access token.
Nothing said in the call is logged or stored here.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any

import numpy as np
from prometheus_client import Counter, Gauge, Histogram

from app.agent import AgentClient, AgentError
from app.asr import Transcriber
from app.audio import SAMPLE_RATE, pcm16_to_float
from app.config import Settings
from app.names import resolve
from app.speech_text import sentences
from app.tts import Speaker, to_pcm16

log = logging.getLogger("voice.session")

ACTIVE_SESSIONS = Gauge("voice_sessions_active", "Voice calls in progress")
TURNS = Counter("voice_turns_total", "Voice turns handled", ["outcome"])
BARGE_INS = Counter("voice_barge_ins_total", "Times the person interrupted the assistant while it was speaking")
FIRST_AUDIO = Histogram("voice_time_to_first_audio_seconds",
                        "From the end of the person's speech to the first audio of the answer",
                        buckets=(0.5, 1, 1.5, 2, 3, 4, 5, 7, 10, 15, 20, 30, 60))

YES = re.compile(r"\b(yes|yeah|yep|yup|correct|right|exactly|sure|that's it|that is it)\b", re.I)
NO = re.compile(r"\b(no|nope|not|wrong|neither)\b", re.I)

Send = Callable[[Any], Awaitable[None]]  # a dict (sent as JSON) or bytes (sent as a binary frame)


class VoiceSession:
    def __init__(self, *, company: str, token: str, send: Send, transcriber: Transcriber, speaker: Speaker,
                 agent: AgentClient, config: Settings, thread_id: str | None = None) -> None:
        self.company = company
        self.thread_id = thread_id     # shared with the chat panel: the same conversation in text or voice
        self._token = token
        self._send = send
        self._asr = transcriber
        self._tts = speaker
        self._agent = agent
        self._config = config

        self.state = "listening"
        self.partner_names: list[str] = []
        self._buffer: list[np.ndarray] = []
        self._buffered = 0               # samples in the current utterance
        self._capturing = False
        self._utterance = 0              # increases with every speech_start: stale partials are dropped
        self._last_partial = 0.0
        self._partial_task: asyncio.Task | None = None
        self._speak_task: asyncio.Task | None = None
        self._turns: set[asyncio.Task] = set()
        self._turn_lock = asyncio.Lock()  # one agent turn at a time per call
        self._interrupts = 0              # increases when the person speaks while the agent thinks or talks
        self._pending_confirm: tuple[str, str, list[str]] | None = None  # (corrected, as heard, names)
        self._closed = False

    # Called by the transport ---------------------------------------------------------------------------------
    async def start(self) -> None:
        ACTIVE_SESSIONS.inc()
        await self._send({"type": "hello", "agent_name": self._config.agent_name, "thread_id": self.thread_id,
                          "vad": {"positive_threshold": self._config.vad_positive_threshold,
                                  "min_speech_ms": self._config.vad_min_speech_ms,
                                  "min_silence_ms": self._config.vad_min_silence_ms,
                                  "pre_speech_pad_ms": self._config.vad_pre_speech_pad_ms,
                                  "max_utterance_seconds": self._config.max_utterance_seconds},
                          "input_sample_rate": SAMPLE_RATE, "output_sample_rate": self._tts.sample_rate})
        self.partner_names = await asyncio.to_thread(self._agent.partner_names, self.company, self._token)
        name = self._config.agent_name
        # AI disclosure first, every call (voice plan): who is speaking and that it is an AI.
        await self._say(f"Hi, I'm {name}, SupplySense's AI assistant. You're talking to an AI, and the call audio "
                        f"isn't recorded. How can I help?")

    def set_token(self, token: str) -> None:
        """A fresh access token from the gateway (tokens last minutes; a call can last longer)."""
        if token:
            self._token = token

    async def speech_start(self) -> None:
        if self._closed:
            return
        if self.state in ("speaking", "thinking"):
            self._interrupts += 1
            if self.state == "speaking":
                BARGE_INS.inc()
            await self._stop_speaking()
        self._utterance += 1
        self._buffer, self._buffered, self._capturing = [], 0, True
        self._last_partial = time.monotonic()
        await self._set_state("listening")

    async def audio(self, chunk: bytes) -> None:
        if self._closed or not self._capturing:
            return
        samples = pcm16_to_float(chunk)
        self._buffer.append(samples)
        self._buffered += len(samples)
        if self._buffered >= self._config.max_utterance_seconds * SAMPLE_RATE:
            await self.speech_end()  # too long: end the turn here
            return
        now = time.monotonic()
        if (now - self._last_partial >= self._config.partial_interval_seconds and self._buffered >= SAMPLE_RATE // 2
                and (self._partial_task is None or self._partial_task.done())):
            self._last_partial = now
            self._partial_task = asyncio.create_task(self._partial(self._utterance, self._joined()))

    async def speech_end(self) -> None:
        if self._closed or not self._capturing:
            return
        self._capturing = False
        samples = self._joined()
        self._buffer, self._buffered = [], 0
        if len(samples) < SAMPLE_RATE // 5:  # under 0.2 s: a click, not speech
            return
        ended = time.monotonic()
        task = asyncio.create_task(self._turn(self._utterance, samples, ended))
        self._turns.add(task)
        task.add_done_callback(self._turns.discard)

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        ACTIVE_SESSIONS.dec()
        for task in [self._partial_task, self._speak_task, *self._turns]:
            if task and not task.done():
                task.cancel()

    # Inside a turn ---------------------------------------------------------------------------------------------
    async def _partial(self, utterance: int, samples: np.ndarray) -> None:
        result = await asyncio.to_thread(self._asr.transcribe, samples, partial=True, hints=self.partner_names)
        if utterance == self._utterance and self._capturing and result.text:
            await self._send({"type": "partial", "text": result.text})

    async def _turn(self, utterance: int, samples: np.ndarray, ended: float) -> None:
        heard = await asyncio.to_thread(self._asr.transcribe, samples, hints=self.partner_names)
        if not heard.text:
            TURNS.labels("silence").inc()
            if utterance == self._utterance:
                await self._set_state("listening")
            return
        await self._send({"type": "final", "text": heard.text, "confidence": heard.confidence})

        message = self._confirmation(heard.text)
        if message is None:  # asked "Did you mean ...?" and now waits for yes or no
            return
        async with self._turn_lock:
            interrupts = self._interrupts
            await self._set_state("thinking")
            try:
                reply = await asyncio.to_thread(self._agent.ask, self.company, self._token, message, self.thread_id)
            except AgentError as error:
                TURNS.labels("error").inc()
                await self._send({"type": "error", "status": error.status, "message": error.spoken})
                await self._say(error.spoken, ended)
                return
            self.thread_id = reply.thread_id
            await self._send({"type": "agent", "thread_id": reply.thread_id, "status": reply.status,
                              "answer": reply.answer, "approval": reply.approval})
            if reply.approval:
                # Step 1: actions are approved on screen. Spoken approval comes with the voice approval policy (step 2).
                spoken = (f"{reply.approval.get('summary') or reply.approval.get('title') or 'I have an action ready.'} "
                          f"This needs your approval. Please approve or reject it on screen.")
            else:
                spoken = reply.answer or ""
            TURNS.labels("waiting" if reply.approval else "answered").inc()
            if self._interrupts != interrupts:
                return  # the person spoke again meanwhile: show this reply, don't talk over them
            await self._say(spoken, ended)

    def _confirmation(self, text: str) -> str | None:
        """The message for the agent, after checking company names. None = a question was asked instead."""
        if self._pending_confirm:
            corrected, as_heard, _ = self._pending_confirm
            self._pending_confirm = None
            if YES.search(text) and not NO.search(text):
                return corrected
            if NO.search(text) and len(text.split()) <= 4:
                return as_heard
            # Anything else is a new request: handle it normally (below).
        result = resolve(text, self.partner_names, self._config.name_sure, self._config.name_ask)
        if result.unsure:
            names = [m.name for m in result.unsure]
            self._pending_confirm = (result.text, text, names)
            question = f"Did you mean {' and '.join(names)}?"
            task = asyncio.create_task(self._say(question))
            self._turns.add(task)
            task.add_done_callback(self._turns.discard)
            TURNS.labels("confirm_name").inc()
            return None
        return result.text

    # Speaking ----------------------------------------------------------------------------------------------------
    async def _say(self, text: str, ended: float | None = None) -> None:
        """Speak text sentence by sentence; a barge-in cancels it (see speech_start)."""
        parts = sentences(text, self._config.tts_max_chars)
        if not parts or self._closed:
            await self._set_state("listening")
            return
        await self._stop_speaking()
        self._speak_task = asyncio.create_task(self._speak(parts, ended))
        await asyncio.wait([self._speak_task])  # doesn't raise when the speech is cancelled by a barge-in

    async def _speak(self, parts: list[str], ended: float | None) -> None:
        await self._set_state("speaking")
        first = True
        for sentence in parts:
            samples = await asyncio.to_thread(self._tts.speak, sentence)
            if first and ended is not None:
                FIRST_AUDIO.observe(time.monotonic() - ended)
            first = False
            await self._send({"type": "audio_start", "sample_rate": self._tts.sample_rate})
            await self._send(to_pcm16(samples))
        await self._send({"type": "audio_end"})
        await self._set_state("listening")

    async def _stop_speaking(self) -> None:
        if self._speak_task and not self._speak_task.done():
            self._speak_task.cancel()
            await asyncio.wait([self._speak_task])
            await self._send({"type": "audio_stop"})

    async def _set_state(self, state: str) -> None:
        if state != self.state and not self._closed:
            self.state = state
            await self._send({"type": "state", "state": state})

    def _joined(self) -> np.ndarray:
        return np.concatenate(self._buffer) if self._buffer else np.zeros(0, dtype=np.float32)
