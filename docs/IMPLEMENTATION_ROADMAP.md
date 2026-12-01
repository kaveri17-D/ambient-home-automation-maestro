# Ziva (built on Ambient) — Phased Implementation Roadmap (`IMPLEMENTATION_ROADMAP.md`)

**Status:** Stage 0 Planning Deliverable (No Stage 1+ code written yet)  
**Guiding Order:** `Hindi + Marathi + English → Voice-Controlled Smart Home → Natural Voice Responses → Wake Word → Other Indian Languages → Dialects → Physical Smart Speaker`

---

## Stage Gates & Checkpoints

Before beginning each implementation stage:
1. Create a Git checkpoint commit/branch for clean rollback.
2. Inspect affected files and preserve all existing REST APIs, 8 LangGraph agents, JWT + `user_id` isolation, MQTT bridge, simulator, and frontend routes.
3. Implement only the approved stage scope.
4. Run full backend `pytest`, `ruff`, frontend `lint`/`tsc`/`build`, and new voice tests.

---

## Detailed 8-Stage Execution Plan

| Stage | Target Roadmap Phase | Scope & Deliverables | Exit Criteria |
|---|---|---|---|
| **Stage 0 (Current)** | Planning & Audit | Inspect committed codebase; produce `VOICE_ARCHITECTURE.md`, `MULTILINGUAL_STRATEGY.md`, `MODEL_SELECTION_REPORT.md`, `IMPLEMENTATION_ROADMAP.md`, `VOICE_TEST_PLAN.md`. | User reviews and approves Stage 0 plans before any code edits. |
| **Stage 1** | Week 1 — Speech Infrastructure | Create `backend/app/voice/` modular adapters (`audio_capture`, `vad`, `wake_word`, `speech_recognition`, `language_detection`, `dialect_detection`, `conversation`, `llm`, `tool_router`, `text_to_speech`, `voice_session.py`), voice DB preferences table (Alembic migration), `/api/v1/voice/*` endpoints, `/ws/voice` (user-scoped), and frontend mic/transcript UI component. | User speaks into browser mic; live audio passes Silero VAD -> ASR adapter -> transcription rendered in UI with automated backend/WS tests passing. |
| **Stage 2** | Model Evaluation (Benchmarks) | Build reproducible benchmark runner against `Dhee-NxtGen-Qwen3-Indic`, `Qwen3 Instruct`, `IndicConformer`, `IndicTranscribe` (if accessible), `Indic-Speak`, `Maya 2 Native`, and `IndicF5` using Hindi, Marathi, English, and code-mixed fixtures + `Kathbath`/`Svarah`/`IndicCMix` samples. Update `docs/VOICE_MODEL_BENCHMARKS.md`. | Recorded quantitative WER, tool-call accuracy, latency, and VRAM telemetry driving model adapter defaults. |
| **Stage 3** | Week 2 — Multilingual Conversation | Implement language + code-switch detection (`hi-IN`, `mr-IN`, `en-IN`, Hinglish, Marathi-English), Roman-script normalization, user language preferences (`GET/PUT /api/v1/voice/preferences`), and multi-turn conversation memory (short-term room/device context). | Multi-turn Hindi, Marathi, Hinglish, and English dialogue works end to end with preferred-language responses. |
| **Stage 4** | Week 3 — Smart Home Tool Integration | Connect voice `tool_router` to existing `DeviceAgent` / `control_device` / `Room` / `Sensor` / `AutomationRule` / Personal Assistant tools (reminders, timers, alarms, weather). Enforce strict Pydantic validation, `get_owned_*` checks, sensitive-action confirmation, and hybrid offline command parser. | Full voice control of simulated & MQTT smart home (single, multi-device, follow-up, and routine creation) with zero unauthorized/cross-user actions. |
| **Stage 5** | Week 4 & 5 — Natural Voice & Wake Word | Integrate selected streaming TTS adapter (`Indic-Speak` / `Maya 2 Native`), audio playback + barge-in interruption, standby listening buffer, conversation timeout, and custom multilingual `"Hey Ziva"` wake-word prototype + evaluation. | Hands-free `"Hey Ziva"` -> spoken command -> natural spoken Indian-language response + barge-in interruption verified. |
| **Stage 6** | Week 6 — Indian Language Expansion | Implement `language_registry` covering all 22 scheduled Indian languages + English; expand Tier 2 (Bengali, Tamil, Telugu, Gujarati, Kannada, Malayalam, Punjabi, Odia, Assamese, Urdu, Konkani) per verified model support + language-specific test suites. | Registry reports accurate per-language support & evaluation status; Tier 2 automated test suite passes. |
| **Stage 7** | Week 7 & Security/Privacy Hardening | Add regional dialect detection hints (starting Marathi: Standard/Puneri/Varhadi/Kolhapuri/Malvani/Ahirani; Hindi: Standard/Bhojpuri/Awadhi/Braj/Haryanvi/Bundeli), consent-gated correction feedback (`store_audio_samples=False` default), configurable retention, and full multi-user voice privacy audit. | Zero permanent audio stored by default; consent gating and cross-user isolation verified across `/ws/voice` and memory. |
| **Stage 8** | Week 8 — Hardware Voice Satellite & Deployment | Build `hardware/voice_satellite/` ESP32 I2S mic/speaker firmware, voice inference service deployment templates, disconnect/reconnect recovery, monitoring, and end-to-end latency testing. | Working ESP32 voice satellite + dashboard + cloud/hybrid inference deployment verified end to end. |

---

## Backward Compatibility Guarantees

- Existing `/api/v1/auth`, `/rooms`, `/devices`, `/sensors`, `/automations`, `/notifications`, `/ai/*`, `/simulator/*`, and `/ws/live` remain unchanged and covered by existing regression tests (`backend/tests/test_backend.py`).
- Existing `frontend/src/app/*` routes remain intact; `VoiceCommandBar` gains Ziva streaming voice integration cleanly without breaking text command fallback.
