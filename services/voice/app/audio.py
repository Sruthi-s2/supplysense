"""Audio formats the voice service accepts, turned into what Whisper needs: 16 kHz, mono, float32 samples in [-1, 1].

Two ways in:
- raw PCM: 16 kHz mono 16-bit little-endian samples. This is what the browser will send over the WebSocket (it
  records, downsamples to 16 kHz and cuts the speech with its VAD, so there is no file header and nothing to decode).
- an audio file (WAV, MP3, WebM, OGG, ...): decoded and resampled with PyAV, the FFmpeg library that faster-whisper
  already includes. Used by the test endpoint and for uploaded recordings.
"""

import io

import numpy as np

SAMPLE_RATE = 16_000
RAW_PCM_TYPES = {"audio/pcm", "audio/l16", "application/octet-stream"}


class AudioError(ValueError):
    """The audio can't be used (empty, wrong format, unreadable). The message is safe to show to the caller."""


def pcm16_to_float(data: bytes) -> np.ndarray:
    """Raw 16-bit little-endian PCM bytes -> float32 samples in [-1, 1]."""
    if not data:
        raise AudioError("No audio received")
    if len(data) % 2:
        raise AudioError("Raw PCM must be 16-bit samples (an even number of bytes)")
    return np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0


def decode_file(data: bytes) -> np.ndarray:
    """Any audio file FFmpeg can read -> 16 kHz mono float32 samples."""
    if not data:
        raise AudioError("No audio received")
    from faster_whisper.audio import decode_audio  # imported here: loads PyAV/FFmpeg only when a file comes in

    try:
        return decode_audio(io.BytesIO(data), sampling_rate=SAMPLE_RATE)
    except Exception as error:  # PyAV raises many different error types for bad files
        raise AudioError("Could not read the audio file") from error


def to_samples(data: bytes, content_type: str) -> np.ndarray:
    """Pick raw PCM or file decoding from the request's Content-Type."""
    kind = content_type.split(";")[0].strip().lower()
    return pcm16_to_float(data) if kind in RAW_PCM_TYPES else decode_file(data)


def duration_seconds(samples: np.ndarray) -> float:
    return len(samples) / SAMPLE_RATE


def normalize(samples: np.ndarray, peak_dbfs: float = -3.0, max_gain_db: float = 20.0) -> np.ndarray:
    """Make quiet audio louder: scale so the loudest sample reaches peak_dbfs (decibels below full scale).
    Never makes audio quieter, and never adds more than max_gain_db, so background hiss is not blown up into "speech"."""
    peak = float(np.abs(samples).max()) if len(samples) else 0.0
    if peak < 1e-4:  # digital silence: nothing to raise
        return samples
    gain = min(10 ** (peak_dbfs / 20) / peak, 10 ** (max_gain_db / 20))
    if gain <= 1.0:
        return samples
    return np.clip(samples * gain, -1.0, 1.0).astype(np.float32)
