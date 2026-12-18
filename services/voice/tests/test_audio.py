import numpy as np
import pytest

from app.audio import (SAMPLE_RATE, AudioError, decode_file, duration_seconds, normalize, pcm16_to_float,
                       to_samples)
from tests.conftest import SAMPLE


def test_pcm16_is_scaled_to_minus_one_to_one():
    pcm = np.array([0, 16384, -32768, 32767], dtype="<i2").tobytes()
    samples = pcm16_to_float(pcm)
    assert samples.dtype == np.float32
    assert samples.tolist() == pytest.approx([0.0, 0.5, -1.0, 32767 / 32768])


def test_pcm16_rejects_empty_and_odd_length():
    with pytest.raises(AudioError):
        pcm16_to_float(b"")
    with pytest.raises(AudioError):
        pcm16_to_float(b"\x00\x00\x00")


def test_wav_file_is_decoded_to_16khz_mono():
    samples = decode_file(SAMPLE.read_bytes())
    assert samples.dtype == np.float32
    assert 5.0 < duration_seconds(samples) < 6.5
    assert np.abs(samples).max() <= 1.0


def test_unreadable_file_is_a_clear_error():
    with pytest.raises(AudioError, match="Could not read"):
        decode_file(b"this is not audio")


def test_content_type_picks_raw_pcm_or_file():
    one_second = np.zeros(SAMPLE_RATE, dtype="<i2").tobytes()
    assert duration_seconds(to_samples(one_second, "audio/pcm; rate=16000")) == 1.0
    assert duration_seconds(to_samples(SAMPLE.read_bytes(), "audio/wav")) > 5.0


def test_quiet_audio_is_raised_to_the_target_peak():
    quiet = np.array([0.0, 0.1, -0.15], dtype=np.float32)
    louder = normalize(quiet, peak_dbfs=-3.0, max_gain_db=20.0)
    assert np.abs(louder).max() == pytest.approx(10 ** (-3 / 20), rel=1e-4)


def test_normalize_caps_the_gain_and_never_makes_audio_quieter():
    hiss = np.array([0.001, -0.001], dtype=np.float32)
    assert np.abs(normalize(hiss, max_gain_db=20.0)).max() == pytest.approx(0.01, rel=1e-4)
    loud = np.array([0.9, -0.95], dtype=np.float32)
    assert normalize(loud) is loud
    silence = np.zeros(10, dtype=np.float32)
    assert normalize(silence) is silence
