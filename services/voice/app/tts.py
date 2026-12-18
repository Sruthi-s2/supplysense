"""Text-to-speech (TTS) with Kokoro-82M through kokoro-onnx.

Why kokoro-onnx and not the `kokoro` package: `kokoro` needs PyTorch (about 2 GB more in the image); kokoro-onnx runs the
same model on ONNX Runtime, which faster-whisper already installs. Kokoro turns text into phonemes with espeak-ng (bundled
by espeakng-loader), then the model turns phonemes into 24 kHz audio.

The model files are downloaded on first start from the kokoro-onnx GitHub release into models_dir (a Docker volume, so
only once) and checked against a SHA-256 hash, so a changed or broken download is never loaded.

Speech is made one sentence at a time (speech_text.sentences): the first sentence plays while the next is generated.
"""

import hashlib
import threading
import time
import urllib.request
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import numpy as np
from prometheus_client import Histogram

from app.config import Settings, settings

TTS_SAMPLE_RATE = 24_000
RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
# SHA-256 of the release files (checked on Dec 18, 2026). A different file is refused.
MODEL_HASHES = {
    "kokoro-v1.0.int8.onnx": "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}

TTS_SECONDS = Histogram("voice_tts_processing_seconds", "Time to turn one sentence into speech", ["engine"],
                        buckets=(0.05, 0.1, 0.25, 0.5, 0.75, 1, 1.5, 2, 3, 5, 10))
TTS_AUDIO_SECONDS = Histogram("voice_tts_audio_seconds", "Length of the speech made for one sentence", ["engine"],
                              buckets=(0.5, 1, 2, 3, 5, 8, 12, 20, 30))


class TtsError(RuntimeError):
    pass


class Speaker(Protocol):
    engine: str
    sample_rate: int

    def ready(self) -> bool: ...

    def load(self) -> None: ...

    def speak(self, text: str) -> np.ndarray:
        """One sentence -> float32 samples in [-1, 1] at sample_rate."""
        ...


def fetch_model_file(name: str, folder: Path) -> Path:
    """Download a release file once, check its hash, and only then move it into place."""
    target = folder / name
    expected = MODEL_HASHES.get(name)
    if target.exists():
        return target
    if expected is None:
        raise TtsError(f"Unknown model file {name}: add its SHA-256 to MODEL_HASHES first")
    folder.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    digest = hashlib.sha256()
    with urllib.request.urlopen(RELEASE + name, timeout=60) as response, open(partial, "wb") as out:
        while chunk := response.read(1 << 20):
            digest.update(chunk)
            out.write(chunk)
    if digest.hexdigest() != expected:
        partial.unlink(missing_ok=True)
        raise TtsError(f"{name}: downloaded file does not match the expected SHA-256")
    partial.rename(target)
    return target


class KokoroSpeaker:
    engine = "kokoro"
    sample_rate = TTS_SAMPLE_RATE

    def __init__(self, config: Settings) -> None:
        self._config = config
        self._model = None
        self._lock = threading.Lock()  # one sentence at a time: the model already uses all its CPU threads

    def ready(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        if self._model is not None:
            return
        with self._lock:
            if self._model is None:
                from kokoro_onnx import Kokoro  # heavy import: only when speech is really needed

                folder = self._config.models_dir / "kokoro"
                model = fetch_model_file(self._config.tts_model_file, folder)
                voices = fetch_model_file("voices-v1.0.bin", folder)
                kokoro = Kokoro(str(model), str(voices))
                if self._config.tts_voice not in kokoro.get_voices():
                    raise TtsError(f"Unknown voice {self._config.tts_voice!r}")
                self._model = kokoro

    def speak(self, text: str) -> np.ndarray:
        self.load()
        started = time.perf_counter()
        with self._lock:
            samples, rate = self._model.create(text, voice=self._config.tts_voice, speed=self._config.tts_speed,
                                               lang="en-us")
        if rate != self.sample_rate:
            raise TtsError(f"Unexpected sample rate {rate}")
        TTS_SECONDS.labels(self.engine).observe(time.perf_counter() - started)
        TTS_AUDIO_SECONDS.labels(self.engine).observe(len(samples) / rate)
        return np.asarray(samples, dtype=np.float32)


def to_pcm16(samples: np.ndarray) -> bytes:
    """float32 [-1, 1] -> 16-bit little-endian PCM bytes (what the browser plays)."""
    return (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2").tobytes()


def to_wav(samples: np.ndarray, sample_rate: int) -> bytes:
    """float32 samples -> a WAV file (16-bit mono), for the test endpoint."""
    import io
    import wave

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(to_pcm16(samples))
    return buffer.getvalue()


@lru_cache
def get_speaker() -> Speaker:
    """The one speaker of this process. Tests replace it with a fake."""
    return KokoroSpeaker(settings)
