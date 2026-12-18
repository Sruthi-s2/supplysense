# Voice service

Internal FastAPI service that gives the existing agents a voice (plan: `claude/voice-plan.md`; ADR 0004: AI components
run as separate services). Speech models are heavy and scale differently from the agents, so they live here; the agents
only ever receive text, exactly like a typed chat message.

Built in steps. **1a:** service skeleton and speech-to-text. **1b:** text-to-speech (Kokoro), company-name
matching, the agent adapter and the call session manager. **1c (this):** the live call WebSocket (`/v1/session`),
reached only through the gateway's `/voice/ws`. Next: 1d the browser call screen with VAD and barge-in.

| Endpoint | What it does |
| --- | --- |
| `GET /health` | Liveness: the process is up |
| `GET /ready` | Readiness: 503 until both speech models are downloaded and loaded |
| `POST /v1/transcribe` | One utterance → text. Optional `?hints=Harbor Foods&hints=…`: names to expect; the answer then also has `resolved_text` (names corrected by sound) and `names` (what matched, score, `sure`). Body: raw audio. `Content-Type: audio/pcm` = 16 kHz mono 16-bit PCM (what the browser will send); any other audio type (WAV, MP3, WebM…) is decoded. Needs `X-Internal-Token`. |
| `POST /v1/speak` | `{"text": "..."}` → a WAV file, cleaned of Markdown and spoken sentence by sentence like a call answer. Needs `X-Internal-Token`. |
| `WS /v1/session?company=…&thread_id=…` | One live call (`app/session.py`). Only the gateway connects: `X-Internal-Token` plus the person's `Authorization: Bearer` token. In: binary 16 kHz PCM, `speech_start` / `speech_end` / `hangup`, and `auth` (a refreshed token, from the gateway). Out: the session's events and 24 kHz PCM speech. |
| `GET /metrics` | Prometheus metrics: `voice_asr_*`, `voice_tts_*`, `voice_sessions_active`, `voice_turns_total`, `voice_barge_ins_total`, `voice_time_to_first_audio_seconds` |

**Speech-to-text:** [faster-whisper](https://github.com/SYSTRAN/faster-whisper), model `small`, 8-bit (int8) on CPU,
English only. Accuracy helpers: quiet audio is raised to a standard level (at most +20 dB), and Whisper gets a short
glossary first (`VOICE_ASR_VOCABULARY` plus the company's partner names as hints), so it prefers business words it
would otherwise mishear ("overdue invoices", not "overjoying voices"). It transcribes finished audio; it is not a true streaming recogniser. Live partial text (step 1b) comes
from re-transcribing the growing audio with fast settings; the final text uses the accurate ones. Transcripts and audio
are never logged or stored.

**Company names:** the recogniser can mishear names it has never seen ("Harbor Foods" → "hardware frauds"), so heard
phrases are compared with the company's partner list by sound (Metaphone) and spelling (Jaro-Winkler) in `app/names.py`.
Score ≥ 0.90: corrected silently. 0.78–0.90 (or two partners almost equally close): the call asks "Did you mean
Harbor Foods?" first.

**Text-to-speech:** [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) through
[kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx), 8-bit model, voice `af_heart`, 24 kHz. It runs on ONNX
Runtime (already installed by faster-whisper) with espeak-ng bundled, so no PyTorch. Answers are cleaned of Markdown
(`app/speech_text.py`) and spoken one sentence at a time, so the first sentence plays while the next is made.

**Call session** (`app/session.py`): one live call. Browser VAD events in (`speech_start`, audio, `speech_end`); out:
`hello` (VAD settings), `partial` text while speaking, `final` text, `agent` (the answer and any approval), and speech
audio per sentence. AI disclosure at the start ("Hi, I'm Wuba, SupplySense's AI assistant…"). Questions go to the same
agents as the chat (`POST /runs` with the caller's own token, `app/agent.py`), sharing the chat's `thread_id`.
Barge-in stops speech at once. Actions waiting for approval are read out and approved on screen (spoken approval comes
in step 2).

Models are downloaded on first start into `/models` (the `voice-models` Docker volume, so only once): Whisper small
(~500 MB, from Hugging Face) and Kokoro (~120 MB, from the kokoro-onnx GitHub release, checked against SHA-256).

Settings (`VOICE_` prefix): `INTERNAL_TOKEN`, `MODELS_DIR`, `PRELOAD`, `ASR_MODEL`, `ASR_DEVICE`, `ASR_COMPUTE_TYPE`,
`ASR_CPU_THREADS`, `ASR_LANGUAGE`, `ASR_BEAM_SIZE`, `ASR_PARTIAL_BEAM_SIZE`, `ASR_VOCABULARY`, `ASR_MAX_HINTS`,
`NORMALIZE_PEAK_DBFS`, `NORMALIZE_MAX_GAIN_DB`, `MAX_UTTERANCE_SECONDS`, `MAX_UPLOAD_BYTES`, `AGENT_NAME`,
`TTS_VOICE`, `TTS_SPEED`, `TTS_MODEL_FILE`, `TTS_MAX_CHARS`, `NAME_SURE`, `NAME_ASK`, `PARTIAL_INTERVAL_SECONDS`,
`VAD_POSITIVE_THRESHOLD`, `VAD_MIN_SPEECH_MS`, `VAD_MIN_SILENCE_MS`, `VAD_PRE_SPEECH_PAD_MS`, `AGENTS_URL`,
`CORE_API_URL`, `AGENT_TIMEOUT_SECONDS`, `MAX_FRAME_BYTES`, `MAX_MESSAGE_CHARS`.

```bash
pip install -r requirements-dev.txt
python -m pytest -q                       # unit tests, with a fake transcriber (no model download)
VOICE_TEST_REAL_MODEL=1 VOICE_MODELS_DIR=./.models python -m pytest -q tests/test_real_model.py tests/test_real_tts.py   # real models
```

Test recordings in `tests/data/` (16 kHz mono), both saying "Show me the overdue invoices for Harbor Foods, and send
them a payment reminder.": `sample_en.wav` is generated (espeak-ng, a robotic voice); `sample_sruthi.wav` is a real
voice recorded on a Mac (metadata removed).
