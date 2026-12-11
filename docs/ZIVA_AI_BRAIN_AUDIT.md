# Ziva AI Brain — Stage 5 Mandatory Codebase Audit (Phase 0)

**Date:** 2026-12-02  
**Repository:** `kaveri17-D/ambient-home-automation-maestro`  
**Live Deployment:** `https://ambient-home-automation-maestro.vercel.app`

---

## 1. Executive Summary

Ambient Home Automation Maestro already has a working full-stack Stage 1–4 foundation covering authentication, user-owned IoT rooms/devices/sensors, an 8-agent LangGraph command pipeline, multilingual speech detection/normalization, coreference resolution, rule-based smart-home tool routing, WebSockets (`/ws/live`, `/ws/voice`), and Vercel serverless deployment (`backend/index.py` + Next.js `frontend/`).

However, Ziva currently behaves primarily as a deterministic command-response router with a single-shot JSON prompt fallback rather than a genuinely conversational, tool-calling AI assistant. Stage 5 can reuse 100% of the existing database schema ownership rules, `control_device()` actuator service, 8 LangGraph agents, speech pipeline, and UI studio while replacing the ad-hoc LLM invocation layer with a structured, free-tier-first multi-provider conversational engine.

---

## 2. Component-by-Component Audit

### 2.1 Existing LLM Adapters (`backend/app/voice/llm/llm_adapter.py`)
- **What exists:**
  - `BaseVoiceLLMAdapter`: Abstract base class with `generate_turn(...)`.
  - `DeterministicMultilingualLLMAdapter`: Offline Stage 3 planner using `_deterministic_intent()` + `_deterministic_plan()` and `_localize_reply()`.
  - `GeminiVoiceLLMAdapter`: Uses `langchain_google_genai.ChatGoogleGenerativeAI` targeting `settings.GEMINI_FLASH_MODEL` (`gemini-2.5-flash`) with single-shot JSON text prompting (`_parse_llm_json()`).
  - `RemoteEndpointVoiceLLMAdapter`: Generic `httpx.AsyncClient` POST adapter used for `VOICE_LLM_ENDPOINT` or Hugging Face Router (`https://router.huggingface.co/v1/chat/completions`, `Qwen/Qwen2.5-7B-Instruct`), also via raw JSON text prompting.
  - `get_voice_llm_adapter()`: Selects `fallback` / `endpoint` / `gemini` / `huggingface_http` / `auto`.
- **Gaps & Incomplete Areas:**
  - No native structured function calling (`tools` / `functionDeclarations` / `tool_calls` loop); relies on fragile regex extraction of `{...}` from free-form text.
  - Defaults to `gemini-2.5-flash` rather than configurable `GEMINI_MODEL=gemini-3.8-flash` + `GEMINI_ENABLED`.
  - No Google Gemini REST streaming or exponential backoff retry/quota classification.
  - No OpenRouter (`:free`-only) or local Ollama (`http://localhost:11434`, `qwen3:4b`) provider support.
  - No daily request budget enforcement, token usage tracking, error categorization (HTTP 401/402/429/5xx), or paid-model blocklist.

### 2.2 Configuration & Deployment (`backend/app/core/config.py`, `backend/requirements.txt`, `vercel.json`)
- **What exists:**
  - Pydantic `Settings` with Vercel detection (`is_vercel`), SQLite `/tmp/ambient.db` ephemeral fallback, PostgreSQL URL normalization, `HF_TOKEN` quote stripping, `GEMINI_API_KEY`, `GEMINI_PRO_MODEL`, `GEMINI_FLASH_MODEL`, and `VOICE_*` env vars.
  - Minimal `backend/requirements.txt` (17 packages) keeping the Vercel FastAPI serverless bundle well under 500 MB.
- **Gaps & Incomplete Areas:**
  - Missing Stage 5 configuration flags: `GEMINI_MODEL`, `GEMINI_ENABLED`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `OPENROUTER_ENABLED`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OLLAMA_ENABLED`, `AI_PRIMARY_PROVIDER`, `AI_FALLBACK_PROVIDER`, `AI_LOCAL_PROVIDER`, `AI_ALLOW_PAID_MODELS`, `AI_DAILY_REQUEST_LIMIT`, `AI_REQUEST_TIMEOUT_SECONDS`.
  - `.env.example` needs updating to document these variables without exposing secrets.

### 2.3 LangGraph Orchestrator & 8 Existing Agents (`backend/app/agents/maestro_graph.py`, `insights.py`, `weather_tool.py`)
- **What exists:**
  - Complete 8-node `StateGraph`: `SupervisorAgent` -> `MemoryAgent` -> `WeatherAgent` -> `PlannerAgent` -> `SafetyMonitoringAgent` -> `EnergyOptimizationAgent` -> `DeviceAgent` -> `NotificationAgent`.
  - Wired to `/api/v1/ai/command`, `/api/v1/ai/history`, `/api/v1/ai/insights/energy`, `/api/v1/ai/insights/safety`, `/api/v1/ai/weather`.
  - `WeatherAgent` (`fetch_outdoor_weather`) uses Open-Meteo (keyless default) or OpenWeather with Redis caching and safe offline fallback.
  - `SafetyMonitoringAgent` (`compute_safety_status`) and `EnergyOptimizationAgent` (`compute_energy_insights`) operate purely against user-owned ORM rows.
- **Gaps & Incomplete Areas:**
  - `SupervisorAgent` uses `_deterministic_intent` only (English keyword heuristics).
  - Sequential single-turn command runner rather than interactive multi-turn tool-calling assistant.
  - **Reuse strategy:** Keep `run_maestro_command`, `compute_energy_insights`, `compute_safety_status`, and `fetch_outdoor_weather` intact and expose them cleanly to Ziva's Stage 5 tool executor rather than re-implementing them.

### 2.4 Stage 1–4 Voice Subsystem (`backend/app/voice/`, `backend/app/api/v1/voice.py`, `backend/app/main.py`)
- **What exists:**
  - **Speech pipeline (`voice_session.py`, `audio_capture/processor.py`, `vad/detector.py`, `speech_recognition/asr_adapter.py`):** Audio validation (size/duration caps, in-memory only, `audio_retained=False`), VAD, ASR (`fallback`, `indic_conformer_http`, `whisper_http`, `huggingface_router` with explicit `remote_error_{code}` diagnostics).
  - **Language ID & Normalization (`language_detection/detector.py`):** Detects `en-IN`, `hi-IN`, `mr-IN`, `hi-en`, `mr-en`, strips multilingual wake words (`Hey Ziva`, `झिवा`, `ज़ीवा`), and normalizes Devanagari/Romanized commands.
  - **Conversation Memory (`voice/conversation/memory.py`):** Loads user-owned `VoiceSession` & `VoiceTurn` rows, performs Turn-to-Turn pronoun coreference (`it`, `usko`, `उसे`, `ते`, etc.) and room carry-over (`there`, `wahan`, `tithe`, etc.), executes actions via `control_device()`, and stores turns in DB.
  - **Stage 4 Tool Router (`voice/tool_router/router.py`):** Handles confirmation follow-ups (`yes`/`हाँ`/`हो`), ambiguity clarification follow-ups, automation rule queries/toggles, scene presets (`Movie Night`, `Good Night`, `Away Mode`, `Morning Wakeup`), read-only sensor/device queries, granular parameters (`brightness`, `target_temp`, `speed`, `mode`), category batches, and sensitive-action confirmations (`lock` unlock, whole-home batch).
  - **REST & WS:** `/api/v1/voice/*` (`languages`, `preferences`, `session`, `transcribe`, `transcribe-file`, `chat`, `sessions/{uuid}/turns`, `speak`) and authenticated `/ws/voice` (`ziva.bearer` subprotocol).
- **Critical Bottlenecks Found:**
  1. In `memory.py`, `route_smart_home_tools` intercepts matching patterns **before** the LLM is ever consulted, returning fixed template strings (`"Your home currently has 4 rooms..."`, etc.) instead of letting the configured LLM respond naturally or handle compound multi-intent messages (`"Turn off the living room lights, reduce the bedroom fan speed to 2, and tell me the temperature"`).
  2. When no external LLM is configured (`GEMINI_API_KEY=""`, `OPENROUTER_ENABLED=false`, `OLLAMA_ENABLED=false`), `route_smart_home_tools` + `DeterministicMultilingualLLMAdapter` work reliably for Stage 3/4 tests, so Stage 5 must preserve that deterministic fallback cleanly when hosted/local LLMs are disabled or unavailable.
  3. Conversation memory only fetches the last 4 turns with no conversation summarization (`context_state` only tracks `last_device_id`, `last_room_id`, `pending_confirmation`, `pending_clarification`) and sends `rooms_snap`/`devices_snap` without secret-redaction checks or productivity state.
  4. There are no productivity models/tools (`reminder`, `alarm`, `timer`, `task`), no safe calculation/unit conversion/translation tools, and no `/api/v1/ai/chat` or AI usage stats endpoint.

### 2.5 Frontend Ziva AI Studio (`frontend/src/components/voice-assistant/ziva-speech-panel.tsx`, `frontend/src/app/ai/page.tsx`, `frontend/src/lib/api.ts`)
- **What exists:**
  - Dual-engine browser voice capture (`Web Speech API` + `MediaRecorder` fallback via `/api/v1/voice/transcribe`).
  - Persistent `/ws/voice` WebSocket client with HTTP `POST /api/v1/voice/chat` fallback, session reset (`New Session`), language/mode selectors, quick-action pills, inline error alerts, turn cards showing language/intent/provider/latency badges, action pills, and browser `speechSynthesis` + audio playback.
- **Gaps & Incomplete Areas:**
  - Frontend does not display multi-tool call execution indicators (`tool_calls` / `tool_results`), clarification prompt affordances, retry action on error, or provider/usage badge clarity (distinguishing live LLM vs. deterministic fallback).
  - `VoiceChatResult` / `api.ts` can be extended cleanly to surface Stage 5 fields and integrate with `/api/v1/ai/chat` or unified `/api/v1/voice/chat` without redesigning the dark glassmorphic UI.

### 2.6 Existing Tests (`backend/tests/`)
- `test_backend.py`: Auth, isolation, device/room/sensor CRUD, automations, LangGraph `/api/v1/ai/*`, simulator, WebSocket `/ws/live`.
- `test_voice_stage1.py`: Language detection/normalization, VAD, ASR adapter HTTP handling, REST/WS voice session isolation.
- `test_voice_stage3.py`: Multi-turn EN/HI/MR/Hinglish switching, pronoun coreference, room carry-over, Gemini/Remote LLM mocking + fallback.
- `test_voice_stage4.py`: Parameter control, batching, scenes, rule toggling, sensor queries, clarification, sensitive unlock confirmation, `"fact"` vs `"ac"` regression.
- **All 25 existing backend tests pass cleanly** and must continue passing unchanged.

---

## 3. Reuse Strategy (Zero Duplication)

| Concern | Existing Component to Reuse | Stage 5 Enhancement |
| --- | --- | --- |
| Device Actuation + MQTT + `/ws/live` | `app.services.device_service.control_device` | Invoked inside validated `tool_executor.py` |
| Multi-Agent Insights & Weather | `maestro_graph.run_maestro_command`, `insights.py`, `weather_tool.py` | Exposed via registered Smart Home & Information tools |
| Speech Capture & Audio Security | `audio_capture/processor.py`, `vad/detector.py`, `asr_adapter.py`, `tts_adapter.py` | Kept intact (`audio_retained=False`) |
| Language Detection & Normalization | `language_detection/detector.py` | Reused for script/language hint + Stage 5 prompt guidance |
| Stage 3/4 Deterministic Rules | `voice/tool_router/router.py`, `DeterministicMultilingualLLMAdapter` | Wrapped cleanly as Stage 5 `DeterministicProvider` fallback |
| Sessions & Persistence | `VoiceSession`, `VoiceTurn`, `VoicePreference` | Extended with summarized context, language overrides, & new `ziva_*` productivity models |
| Frontend Ziva Studio | `ZivaSpeechPanel`, `ZivaOrb`, `api.ts` | Enhanced in-place with tool indicators, retry, clarification cues, and Stage 5 status |
