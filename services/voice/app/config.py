from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VOICE_")

    # Shared secret for the internal HTTP endpoints (the gateway's WebSocket comes in step 1c).
    internal_token: str = ""
    # The assistant's spoken name, used in the AI disclosure at the start of every call.
    agent_name: str = "Wuba"
    # Speech models are downloaded here once and kept in a Docker volume (in the cloud: a persistent volume or baked in).
    models_dir: Path = Path("/models")
    # Load the model when the service starts, so the first person to speak doesn't wait for it.
    preload: bool = True

    # Speech-to-text. "faster-whisper" runs locally and is free; cloud engines come later behind this same setting.
    asr_engine: Literal["faster-whisper"] = "faster-whisper"
    asr_model: str = "small"          # tiny | base | small | medium | large-v3 (bigger: more accurate, slower)
    asr_device: str = "cpu"           # Docker on a Mac has no GPU access, so CPU; "cuda" on a GPU machine
    asr_compute_type: str = "int8"    # 8-bit weights: about 4x less memory than float32, small accuracy cost
    asr_cpu_threads: int = 4
    asr_language: str = "en"          # English only for now (decided in the voice plan)
    asr_beam_size: int = 5            # final transcript: search 5 candidate wordings and keep the best
    asr_partial_beam_size: int = 1    # partial (while still speaking): greedy, as fast as possible
    # Words Whisper should expect, given to it as a short glossary ("initial prompt"): it then prefers these words and
    # spellings ("overdue invoices", not "overjoying voices"). Each company's partner names are added per request.
    asr_vocabulary: str = ("SupplySense, invoice, invoices, overdue invoices, payment reminder, purchase order, "
                           "sales order, supplier, customer, partner, dispute, credit note, goods receipt, shipment, "
                           "delivery, quantity, approve, reject, draft, catalogue, SKU, Wuba")
    asr_max_hints: int = 40           # names per request; the whole glossary must stay short (Whisper reads ~200 tokens)

    # Quiet recordings are raised to this peak level before transcription. At most +20 dB, so silence stays silence.
    normalize_peak_dbfs: float = -3.0
    normalize_max_gain_db: float = 20.0

    # Text-to-speech. "kokoro" = Kokoro-82M through kokoro-onnx: local, free, Apache-2.0. It runs on ONNX Runtime,
    # which faster-whisper already installs, so no PyTorch. Cloud engines come later behind this same setting.
    tts_engine: Literal["kokoro"] = "kokoro"
    tts_voice: str = "af_heart"       # one of Kokoro's 54 voices (af_* = American English female, am_* male, b* British)
    tts_speed: float = 1.0
    tts_model_file: str = "kokoro-v1.0.int8.onnx"   # 8-bit weights: 92 MB instead of 310 MB, almost the same sound
    tts_max_chars: int = 600          # one sentence at most this long (longer ones are cut at a comma or space)

    # Company names: the recogniser may mishear them ("Harbor Foods" -> "hardware frauds"), so heard phrases are
    # compared with the company's partner list by sound and spelling (0..1). At or above name_sure the name is simply
    # corrected; between name_ask and name_sure the person is asked "Did you mean Harbor Foods?".
    name_sure: float = 0.90
    name_ask: float = 0.78

    # Live session. Partial text is re-transcribed at most this often while the person is speaking.
    partial_interval_seconds: float = 0.6
    # Voice activity detection runs in the browser (step 1d); the service sends it these settings when a call starts.
    vad_positive_threshold: float = 0.5   # speech probability that counts as speech
    vad_min_speech_ms: int = 250          # shorter sounds (a cough, a click) are ignored
    vad_min_silence_ms: int = 900         # pause that ends a turn; real speech has ~0.8 s mid-sentence pauses
    vad_pre_speech_pad_ms: int = 300      # audio kept from just before speech started, so the first word isn't cut

    # Where the voice service reaches the agents and the core API (inside the Docker network).
    agents_url: str = "http://agents:8000"
    core_api_url: str = "http://core-api:8000"
    agent_timeout_seconds: float = 120.0  # an agent run can take a while on the local model

    # Live call limits: one audio frame from the browser at most this big (1 s of 16 kHz 16-bit audio), one control
    # message at most this long.
    max_frame_bytes: int = 32_000
    max_message_chars: int = 4_096

    # Limits: one utterance is at most this long, and an uploaded file at most this big.
    max_utterance_seconds: float = 30.0
    max_upload_bytes: int = 10_000_000


settings = Settings()
