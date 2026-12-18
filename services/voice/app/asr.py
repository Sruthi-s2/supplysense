"""Speech-to-text (ASR, automatic speech recognition) with faster-whisper.

faster-whisper is OpenAI's Whisper model re-implemented on CTranslate2, a fast inference engine. It is NOT a true
streaming recogniser: it transcribes a finished piece of audio. Live "partial" text while someone is still speaking is
made by re-transcribing the growing audio every few hundred milliseconds (step 1b), cheaply (beam 1); the final text,
once the browser's VAD says the person stopped, uses the slower, more accurate settings (beam 5).

Two things make it more accurate on SupplySense speech: quiet audio is raised to a standard level first, and Whisper
gets a short glossary (SupplySense words plus the company's partner names) so it prefers business words it would
otherwise mishear ("overdue invoices", not "overjoying voices").

Only text leaves this module. Transcripts are not logged: what callers say can contain business or personal details.
"""

import math
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from collections.abc import Sequence
from typing import Protocol

import numpy as np
from prometheus_client import Histogram

from app.audio import duration_seconds, normalize
from app.config import Settings, settings

# How long transcription takes, and for how much audio. Real-time factor = processing / audio (below 1 = faster than
# real time). "kind" is partial or final.
ASR_SECONDS = Histogram("voice_asr_processing_seconds", "Time to transcribe one piece of audio", ["engine", "kind"],
                        buckets=(0.05, 0.1, 0.25, 0.5, 0.75, 1, 1.5, 2, 3, 5, 10, 30))
ASR_AUDIO_SECONDS = Histogram("voice_asr_audio_seconds", "Length of the audio transcribed", ["engine", "kind"],
                              buckets=(0.5, 1, 2, 3, 5, 8, 12, 20, 30))

# Whisper's own rule for "this was probably silence or noise, not speech": a high no-speech probability together with
# low confidence. Without it Whisper tends to invent text for silence ("Thank you.").
NO_SPEECH_THRESHOLD = 0.6
LOW_LOGPROB_THRESHOLD = -1.0


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str
    audio_seconds: float
    processing_seconds: float
    confidence: float  # 0..1: geometric-mean probability of the recognised tokens (from Whisper's avg log-probability)


class Transcriber(Protocol):
    engine: str

    def ready(self) -> bool: ...

    def load(self) -> None: ...

    def transcribe(self, samples: np.ndarray, *, partial: bool = False, hints: Sequence[str] = ()) -> Transcript: ...


class FasterWhisperTranscriber:
    engine = "faster-whisper"

    def __init__(self, config: Settings) -> None:
        self._config = config
        self._model = None
        # One transcription at a time per process: the model already uses all its CPU threads for one request.
        # More callers at once -> more replicas of this service (in the cloud: more pods), not more threads.
        self._lock = threading.Lock()

    def ready(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        """Download the model the first time (into models_dir, kept in a volume) and load it into memory."""
        if self._model is not None:
            return
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel  # heavy import: only when the model is really needed

                self._model = WhisperModel(
                    self._config.asr_model,
                    device=self._config.asr_device,
                    compute_type=self._config.asr_compute_type,
                    cpu_threads=self._config.asr_cpu_threads,
                    download_root=str(self._config.models_dir / "whisper"),
                )

    def transcribe(self, samples: np.ndarray, *, partial: bool = False, hints: Sequence[str] = ()) -> Transcript:
        self.load()
        kind = "partial" if partial else "final"
        prompt = glossary(self._config.asr_vocabulary, hints, self._config.asr_max_hints)
        audio = normalize(samples, self._config.normalize_peak_dbfs, self._config.normalize_max_gain_db)
        started = time.perf_counter()
        with self._lock:
            segments, info = self._model.transcribe(
                audio,
                initial_prompt=prompt,
                language=self._config.asr_language,
                beam_size=self._config.asr_partial_beam_size if partial else self._config.asr_beam_size,
                temperature=0.0 if partial else (0.0, 0.2, 0.4, 0.6, 0.8, 1.0),  # final: retry warmer if unsure
                vad_filter=False,                 # the browser's VAD already cut out the speech
                condition_on_previous_text=False,  # each utterance stands alone: stops errors carrying over
                without_timestamps=True,
            )
            segments = list(segments)  # transcription runs while this generator is read
        elapsed = time.perf_counter() - started

        spoken = [s for s in segments
                  if not (s.no_speech_prob > NO_SPEECH_THRESHOLD and s.avg_logprob < LOW_LOGPROB_THRESHOLD)]
        text = " ".join(s.text.strip() for s in spoken).strip()
        if _repeats_glossary(text, prompt):
            # On near-silence Whisper sometimes just repeats its glossary back: that is not something the person said.
            text, spoken = "", []
        audio_seconds = duration_seconds(samples)
        ASR_SECONDS.labels(self.engine, kind).observe(elapsed)
        ASR_AUDIO_SECONDS.labels(self.engine, kind).observe(audio_seconds)
        return Transcript(text=text, language=info.language, audio_seconds=round(audio_seconds, 2),
                          processing_seconds=round(elapsed, 3), confidence=_confidence(spoken))


def glossary(vocabulary: str, hints: Sequence[str], max_hints: int) -> str:
    """The text Whisper reads before the audio: SupplySense words, then this company's names (cleaned, no repeats)."""
    names: list[str] = []
    for hint in hints:
        name = " ".join(str(hint).split())[:60]
        if name and name.isprintable() and name.lower() not in {n.lower() for n in names}:
            names.append(name)
    words = ", ".join([vocabulary.strip(" ,"), *names[:max_hints]]).strip(" ,")
    return f"Glossary: {words}." if words else ""


def _repeats_glossary(text: str, prompt: str) -> bool:
    cleaned = text.lower().strip(" .,!?")
    return bool(cleaned) and len(cleaned) > 12 and cleaned in prompt.lower()


def _confidence(segments: list) -> float:
    """Average log-probability of the tokens, weighted by segment length, turned back into a probability (0..1)."""
    weights = [max(s.end - s.start, 0.01) for s in segments]
    if not segments:
        return 0.0
    mean = sum(s.avg_logprob * w for s, w in zip(segments, weights)) / sum(weights)
    return round(math.exp(mean), 3)


@lru_cache
def get_transcriber() -> Transcriber:
    """The one transcriber of this process. Tests replace it with a fake (app.dependency_overrides)."""
    return FasterWhisperTranscriber(settings)
