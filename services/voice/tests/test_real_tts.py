"""The real Kokoro model. Downloads ~120 MB the first time, so it is off by default. Run it with:
VOICE_TEST_REAL_MODEL=1 VOICE_MODELS_DIR=./.models python -m pytest -q tests/test_real_tts.py
"""

import os

import pytest

from app.config import Settings
from app.tts import KokoroSpeaker

pytestmark = pytest.mark.skipif(os.environ.get("VOICE_TEST_REAL_MODEL") != "1", reason="set VOICE_TEST_REAL_MODEL=1")


def test_kokoro_speaks_a_sentence():
    speaker = KokoroSpeaker(Settings())
    samples = speaker.speak("Hi, I'm Wuba, SupplySense's AI assistant.")
    seconds = len(samples) / speaker.sample_rate
    assert 1.5 < seconds < 6
    assert 0.05 < float(abs(samples).max()) <= 1.0
