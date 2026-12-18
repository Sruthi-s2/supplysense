import numpy as np

from app.audio import SAMPLE_RATE
from app.config import settings
from tests.conftest import SAMPLE, TOKEN


def pcm(seconds: float) -> bytes:
    return np.zeros(int(SAMPLE_RATE * seconds), dtype="<i2").tobytes()


def test_health_and_metrics(client):
    assert client.get("/health").json() == {"status": "ok"}
    client.post("/v1/transcribe", content=pcm(1), headers={**TOKEN, "Content-Type": "audio/pcm"})
    text = client.get("/metrics").text
    assert 'http_requests_total{method="POST",route="/v1/transcribe",service="voice",status="200"}' in text


def test_ready_only_once_both_models_are_loaded(client, fake, speaker):
    fake.loaded = False
    assert client.get("/ready").status_code == 503
    fake.loaded, speaker.loaded = True, False
    assert client.get("/ready").status_code == 503
    speaker.loaded = True
    body = client.get("/ready").json()
    assert body["status"] == "ready" and body["tts"]["engine"] == "fake"


def test_transcribe_needs_the_internal_token(client):
    assert client.post("/v1/transcribe", content=pcm(1), headers={"Content-Type": "audio/pcm"}).status_code == 401
    wrong = {"X-Internal-Token": "wrong", "Content-Type": "audio/pcm"}
    assert client.post("/v1/transcribe", content=pcm(1), headers=wrong).status_code == 401


def test_transcribe_raw_pcm(client, fake):
    response = client.post("/v1/transcribe", content=pcm(2), headers={**TOKEN, "Content-Type": "audio/pcm"})
    assert response.status_code == 200
    assert response.json() == {"text": "hello", "language": "en", "audio_seconds": 2.0, "processing_seconds": 0.01,
                               "confidence": 0.9, "engine": "fake", "resolved_text": "hello", "names": []}
    assert len(fake.calls[0]) == 2 * SAMPLE_RATE


def test_transcribe_wav_file(client, fake):
    response = client.post("/v1/transcribe", content=SAMPLE.read_bytes(),
                           headers={**TOKEN, "Content-Type": "audio/wav"})
    assert response.status_code == 200
    assert response.json()["audio_seconds"] > 5.0


def test_bad_audio_is_a_400(client):
    headers = {**TOKEN, "Content-Type": "audio/wav"}
    assert client.post("/v1/transcribe", content=b"", headers=headers).status_code == 400
    assert client.post("/v1/transcribe", content=b"not audio", headers=headers).status_code == 400


def test_too_long_or_too_big_is_a_413(client, fake):
    too_long = pcm(settings.max_utterance_seconds + 1)
    assert client.post("/v1/transcribe", content=too_long,
                       headers={**TOKEN, "Content-Type": "audio/pcm"}).status_code == 413
    too_big = b"\x00" * (settings.max_upload_bytes + 2)
    assert client.post("/v1/transcribe", content=too_big,
                       headers={**TOKEN, "Content-Type": "audio/pcm"}).status_code == 413
    assert fake.calls == []


def test_hints_reach_the_transcriber(client, fake):
    response = client.post("/v1/transcribe?hints=Harbor%20Foods&hints=Ember%20Roasters", content=pcm(1),
                           headers={**TOKEN, "Content-Type": "audio/pcm"})
    assert response.status_code == 200
    assert fake.hints == [["Harbor Foods", "Ember Roasters"]]


def test_misheard_partner_name_is_resolved(client, fake):
    fake.text = "Show me the overdue invoices for hardware frauds"
    response = client.post("/v1/transcribe?hints=Harbor%20Foods&hints=Ember%20Roasters", content=pcm(1),
                           headers={**TOKEN, "Content-Type": "audio/pcm"})
    body = response.json()
    assert body["text"] == "Show me the overdue invoices for hardware frauds"
    assert body["resolved_text"] == "Show me the overdue invoices for Harbor Foods"
    assert body["names"][0]["name"] == "Harbor Foods" and body["names"][0]["sure"] is False


def test_speak_returns_a_wav_with_one_part_per_sentence(client, speaker):
    response = client.post("/v1/speak", json={"text": "**Harbor Foods** owes $4,200. I can send a reminder."},
                           headers=TOKEN)
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.content[:4] == b"RIFF"
    assert response.headers["x-sentences"] == "2"
    assert speaker.said == ["Harbor Foods owes $4,200.", "I can send a reminder."]


def test_speak_needs_the_token_and_some_text(client):
    assert client.post("/v1/speak", json={"text": "hi"}).status_code == 401
    assert client.post("/v1/speak", json={"text": ""}, headers=TOKEN).status_code == 422
    assert client.post("/v1/speak", json={"text": "```code only```"}, headers=TOKEN).status_code == 400


def test_a_model_file_with_the_wrong_hash_is_refused(tmp_path, monkeypatch):
    import io

    import pytest

    from app import tts

    monkeypatch.setattr(tts.urllib.request, "urlopen", lambda url, timeout: io.BytesIO(b"not the model"))
    with pytest.raises(tts.TtsError, match="SHA-256"):
        tts.fetch_model_file("voices-v1.0.bin", tmp_path)
    assert list(tmp_path.iterdir()) == []  # nothing half-downloaded is left behind
