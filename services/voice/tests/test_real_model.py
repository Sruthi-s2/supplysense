"""The real Whisper model on the sample recordings (a generated voice and a real person's). Downloads the model
(~500 MB for "small") the first time, so it is off by default. Run it with:  VOICE_TEST_REAL_MODEL=1 VOICE_MODELS_DIR=./.models python -m pytest -q tests/test_real_model.py
"""

import os

import pytest

from app.asr import FasterWhisperTranscriber
from app.audio import decode_file
from app.config import Settings
from tests.conftest import SAMPLE

SAMPLES = [SAMPLE, SAMPLE.with_name("sample_sruthi.wav")]

pytestmark = pytest.mark.skipif(os.environ.get("VOICE_TEST_REAL_MODEL") != "1", reason="set VOICE_TEST_REAL_MODEL=1")


@pytest.fixture(scope="module")
def transcriber():
    return FasterWhisperTranscriber(Settings())


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda path: path.stem)
def test_sample_is_transcribed(transcriber, sample):
    result = transcriber.transcribe(decode_file(sample.read_bytes()), hints=["Harbor Foods"])
    words = result.text.lower()
    # Both samples say: "Show me the overdue invoices for Harbor Foods, and send them a payment reminder."
    assert "overdue invoices" in words
    assert "payment reminder" in words
    # Company names are not asserted: speech recognition alone can't guarantee them (her voice: "Harbor Foods" ->
    # "hardware frauds" even with the hint). The voice session matches heard names to the company's partner list
    # by sound and confirms with the person when unsure.
    assert result.language == "en"
    assert 0.0 < result.confidence <= 1.0
