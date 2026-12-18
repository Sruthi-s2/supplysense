import os

# Before the app is imported: a known token, and no model loading in unit tests.
os.environ.setdefault("VOICE_INTERNAL_TOKEN", "test-token")
os.environ.setdefault("VOICE_PRELOAD", "false")

from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.asr import Transcript, get_transcriber  # noqa: E402
from app.audio import duration_seconds  # noqa: E402
from app.main import app  # noqa: E402
from app.tts import get_speaker  # noqa: E402

SAMPLE = Path(__file__).parent / "data" / "sample_en.wav"
TOKEN = {"X-Internal-Token": "test-token"}


class FakeTranscriber:
    """Stands in for Whisper: records what it was given and answers instantly."""

    engine = "fake"

    def __init__(self) -> None:
        self.loaded = True
        self.calls: list[np.ndarray] = []
        self.hints: list[list[str]] = []
        self.text = "hello"

    def ready(self) -> bool:
        return self.loaded

    def load(self) -> None:
        self.loaded = True

    def transcribe(self, samples: np.ndarray, *, partial: bool = False, hints=()) -> Transcript:
        self.calls.append(samples)
        self.hints.append(list(hints))
        return Transcript(text=self.text, language="en", audio_seconds=round(duration_seconds(samples), 2),
                          processing_seconds=0.01, confidence=0.9)


class FakeSpeaker:
    """Stands in for Kokoro: 0.1 s of quiet tone per sentence, and records what it was asked to say."""

    engine = "fake"
    sample_rate = 24_000

    def __init__(self) -> None:
        self.loaded = True
        self.said: list[str] = []

    def ready(self) -> bool:
        return self.loaded

    def load(self) -> None:
        self.loaded = True

    def speak(self, text: str) -> np.ndarray:
        self.said.append(text)
        return np.full(2400, 0.1, dtype=np.float32)


@pytest.fixture
def fake() -> FakeTranscriber:
    return FakeTranscriber()


@pytest.fixture
def speaker() -> FakeSpeaker:
    return FakeSpeaker()


@pytest.fixture
def client(fake, speaker):
    app.dependency_overrides[get_transcriber] = lambda: fake
    app.dependency_overrides[get_speaker] = lambda: speaker
    yield TestClient(app)
    app.dependency_overrides.clear()
