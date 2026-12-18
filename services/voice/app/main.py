"""SupplySense voice service. Turns speech into text and text into speech for the existing agents.

The agents never see audio: this service hands them text, exactly like a typed chat message. The HTTP endpoints here
are for testing each piece; a live call is a VoiceSession (app.session), reached through the gateway's WebSocket from
step 1c.
"""

import asyncio
import hmac
import json
import logging
import re
import threading
from contextlib import asynccontextmanager

import numpy as np

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, WebSocket, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.agent import AgentClient, get_agent_client
from app.asr import Transcriber, get_transcriber
from app.audio import AudioError, duration_seconds, to_samples
from app.config import settings
from app.metrics import instrument
from app.names import resolve
from app.session import VoiceSession
from app.speech_text import sentences
from app.tts import Speaker, get_speaker, to_wav

log = logging.getLogger("voice")
COMPANY = re.compile(r"[a-z0-9][a-z0-9-]{0,99}")
THREAD = re.compile(r"[A-Za-z0-9-]{1,36}")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.preload:
        # Load in the background: /health answers at once, /ready only once the model is in memory.
        threading.Thread(target=_preload, name="asr-preload", daemon=True).start()
    yield


def _preload() -> None:
    try:
        get_transcriber().load()
        log.info("Speech-to-text model loaded: %s (%s)", settings.asr_model, settings.asr_compute_type)
    except Exception:
        log.exception("Could not load the speech-to-text model")
    try:
        get_speaker().load()
        log.info("Text-to-speech model loaded: %s, voice %s", settings.tts_model_file, settings.tts_voice)
    except Exception:
        log.exception("Could not load the text-to-speech model")


app = FastAPI(title="SupplySense voice service", version="0.2.0", lifespan=lifespan)
instrument(app, "voice")


def internal_only(x_internal_token: str = Header(default="")) -> None:
    if not settings.internal_token or not hmac.compare_digest(x_internal_token, settings.internal_token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Internal service: token required")


class NameMatchOut(BaseModel):
    heard: str
    name: str
    score: float
    sure: bool


class TranscriptOut(BaseModel):
    text: str
    language: str
    audio_seconds: float
    processing_seconds: float
    confidence: float
    engine: str
    # With hints: the text with partner names corrected by sound, and what was matched. A match with sure=false is
    # one the live call would confirm first ("Did you mean Harbor Foods?").
    resolved_text: str
    names: list[NameMatchOut]


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@app.get("/health")
def health() -> dict:
    """Liveness: the process is up (the model may still be loading)."""
    return {"status": "ok"}


@app.get("/ready")
def ready(transcriber: Transcriber = Depends(get_transcriber), speaker: Speaker = Depends(get_speaker)) -> dict:
    """Readiness: both models are loaded and calls can be served. 503 while either is still downloading or loading."""
    if not transcriber.ready():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Speech-to-text model is still loading")
    if not speaker.ready():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Text-to-speech model is still loading")
    return {"status": "ready", "asr": {"engine": transcriber.engine, "model": settings.asr_model},
            "tts": {"engine": speaker.engine, "voice": settings.tts_voice}}


@app.post("/v1/transcribe", response_model=TranscriptOut, dependencies=[Depends(internal_only)])
async def transcribe(request: Request, hints: list[str] = Query(default=[], max_length=100),
                     transcriber: Transcriber = Depends(get_transcriber)) -> TranscriptOut:
    """Transcribe one utterance. Body: raw audio bytes.
    Content-Type audio/pcm = 16 kHz mono 16-bit PCM (what the browser sends); any other audio type is decoded.
    hints: names to expect, e.g. ?hints=Harbor Foods&hints=Ember Roasters (the voice session sends the partner names)."""
    declared = int(request.headers.get("content-length") or 0)
    if declared > settings.max_upload_bytes:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Audio is too large")
    body = await request.body()
    if len(body) > settings.max_upload_bytes:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Audio is too large")
    try:
        samples = await run_in_threadpool(to_samples, body, request.headers.get("content-type", ""))
    except AudioError as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error
    if duration_seconds(samples) > settings.max_utterance_seconds:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE,
                            f"One utterance can be at most {settings.max_utterance_seconds:g} seconds")
    # Transcription is CPU work: run it in a worker thread so the server keeps answering other requests meanwhile.
    result = await run_in_threadpool(lambda: transcriber.transcribe(samples, hints=hints))
    names = resolve(result.text, hints, settings.name_sure, settings.name_ask)
    return TranscriptOut(engine=transcriber.engine, resolved_text=names.text,
                         names=[NameMatchOut(heard=m.heard, name=m.name, score=m.score, sure=m.sure)
                                for m in names.matches], **result.__dict__)


@app.post("/v1/speak", dependencies=[Depends(internal_only)], response_class=Response,
          responses={200: {"content": {"audio/wav": {}}}})
async def speak(data: SpeakIn, speaker: Speaker = Depends(get_speaker)) -> Response:
    """Text -> a WAV file, cleaned and spoken sentence by sentence exactly like a call answer (for testing)."""
    parts = sentences(data.text, settings.tts_max_chars)
    if not parts:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Nothing to say")
    pause = np.zeros(int(speaker.sample_rate * 0.25), dtype=np.float32)  # a short pause between sentences
    audio = []
    for part in parts:
        audio += [await run_in_threadpool(speaker.speak, part), pause]
    return Response(to_wav(np.concatenate(audio), speaker.sample_rate), media_type="audio/wav",
                    headers={"X-Sentences": str(len(parts))})


@app.websocket("/v1/session")
async def call(ws: WebSocket, company: str = "", thread_id: str | None = None,
               transcriber: Transcriber = Depends(get_transcriber), speaker: Speaker = Depends(get_speaker),
               agent: AgentClient = Depends(get_agent_client)) -> None:
    """One live call. Only the gateway connects here: it has checked the person's login and the page's origin, and
    sends X-Internal-Token plus the person's access token. Frames from the gateway:
        binary                               16 kHz mono 16-bit PCM audio while the person speaks
        {"type": "speech_start" | "speech_end" | "hangup"}   from the browser's VAD / call screen
        {"type": "auth", "access_token": ...}               a refreshed token (the gateway only, never the browser)
    Frames back: see app.session."""
    internal = ws.headers.get("x-internal-token", "")
    bearer = ws.headers.get("authorization", "")
    if not settings.internal_token or not hmac.compare_digest(internal, settings.internal_token) \
            or not bearer.startswith("Bearer ") or not COMPANY.fullmatch(company) \
            or (thread_id is not None and not THREAD.fullmatch(thread_id)):
        await ws.close(code=1008)  # before accept: the connection is refused (HTTP 403)
        return
    await ws.accept()
    if not transcriber.ready() or not speaker.ready():
        await ws.send_json({"type": "error", "status": 503, "message": "Voice is still starting. Try again in a minute."})
        await ws.close(code=1013)
        return

    lock = asyncio.Lock()  # several tasks of the session send; one frame at a time on the socket

    async def send(message) -> None:
        async with lock:
            if isinstance(message, bytes):
                await ws.send_bytes(message)
            else:
                await ws.send_json(message)

    session = VoiceSession(company=company, token=bearer.removeprefix("Bearer "), send=send,
                           transcriber=transcriber, speaker=speaker, agent=agent, config=settings,
                           thread_id=thread_id)
    starting = asyncio.create_task(session.start())  # the greeting plays while frames keep coming in (barge-in)
    try:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            if message.get("bytes") is not None:
                if len(message["bytes"]) <= settings.max_frame_bytes:
                    await session.audio(message["bytes"])
                continue
            text = message.get("text") or ""
            if len(text) > settings.max_message_chars:
                continue
            try:
                event = json.loads(text)
            except ValueError:
                continue
            kind = event.get("type") if isinstance(event, dict) else None
            if kind == "speech_start":
                await session.speech_start()
            elif kind == "speech_end":
                await session.speech_end()
            elif kind == "auth":
                session.set_token(str(event.get("access_token") or ""))
            elif kind == "hangup":
                break
    except Exception:
        log.exception("voice call failed company=%s", company)  # never what was said, only that it failed
    finally:
        starting.cancel()
        await session.close()
        try:
            await ws.close()
        except RuntimeError:
            pass  # already closed by the other side
