"""SupplySense voice service. Turns speech into text and text into speech for the existing agents.

The agents never see audio: this service hands them text, exactly like a typed chat message. The HTTP endpoints here
are for testing each piece; a live call is a VoiceSession (app.session), reached through the gateway's WebSocket from
step 1c.
"""

import hmac
import logging
import threading
from contextlib import asynccontextmanager

import numpy as np

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.asr import Transcriber, get_transcriber
from app.audio import AudioError, duration_seconds, to_samples
from app.config import settings
from app.metrics import instrument
from app.names import resolve
from app.speech_text import sentences
from app.tts import Speaker, get_speaker, to_wav

log = logging.getLogger("voice")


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
