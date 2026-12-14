# Ziva — Complete Software & Runtime Architecture (`ZIVA_COMPLETE_ARCHITECTURE.md`)

**Baseline:** Commit `6cb46aa` + Completion Sprint (`main`)  
**Scope:** End-to-end software architecture across AI Brain, Persistent Memory, Voice Pipeline, Smart Home & Simulator, Personal Assistant, Households, Security, and Runtime Separation.

---

## 1. System Subsystems & Verified Status

| Subsystem | Status | Implementation Highlights |
|---|---|---|
| **AI Brain & Providers** | **COMPLETE** | `OllamaProvider` (`qwen3:4b-instruct`, local-first), optional `GeminiProvider`, optional `OpenRouterProvider` (`:free` only), `DeterministicMultilingualProvider` fallback, `usage_tracker.py`. |
| **LangGraph Orchestration** | **COMPLETE** | 8 preserved agents in `maestro_graph.py` + `conversation_engine.py` + **40 Pydantic-validated tools** in `tool_registry.py` / `tool_executor.py`. |
| **Persistent Long-Term Memory** | **COMPLETE** | `UserMemory` (`user_memories`), `memory_service.py` (upsert deduplication, relevance + recency scoring), `/api/v1/memories`, 4 AI tools (`save_memory`, `get_memories`, `update_memory`, `delete_memory`), automatic prompt context injection, Settings UI. |
| **Voice Pipeline** | **PARTIAL** (EN/HI verified; MR ASR partial) | `EnergyVADAdapter` + `FasterWhisperLocalASRAdapter` (`small` / `large-v3-turbo`) + `detector.py` + `NeuralLocalTTSAdapter` (`piper_onnx` EN/HI, `mms_tts_mar` MR, `espeak-ng` / `none` fallback). |
| **Smart Home & Simulator** | **SIMULATED** (Software complete) | `Room`, `Device`, `Sensor`, `AutomationRule`, `device_service.py`, `automation_engine.py`, `iot_simulator`, `mqtt_bridge` (physical hardware pending). |
| **Reminders, Alarms, Timers, Tasks** | **COMPLETE** | `ZivaReminder`, `ZivaAlarm`, `ZivaTimer`, `ZivaTask`, REST CRUD, AI tools, due-timer completion tick (`process_due_timers`), Web UI. |
| **Calendar & Scheduled Actions** | **COMPLETE** | `CalendarEvent` + overlap conflict detection, `ScheduledAction` (delayed & daily/weekday recurring actions, offline failure recovery, sensitive lock confirmation guard), local 5 s background scheduler tick + `/scheduler/tick`, Web UI. |
| **Households & Multi-User Roles** | **COMPLETE** | `Household`, `HouseholdMember` (`owner`, `admin`, `member`, `guest` read-only), `Room.household_id` sharing, enforced across REST (`deps.py`, `rooms.py`, `devices.py`) and AI tools (`tool_executor.py`), Settings UI. |
| **Google OAuth 2.0 / OIDC** | **EXTERNALLY BLOCKED** (Code complete) | PKCE S256, CSRF state/nonce, single-use `jti` handoff, account linking, 14 mocked tests pass. Blocked on Google Cloud credentials (`GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`). |
| **Web Control Center** | **COMPLETE** | Next.js 15 + React 19 + TypeScript (15 static routes: `/`, `/ai`, `/rooms`, `/devices`, `/sensors`, `/automations`, `/activity`, `/simulator`, `/productivity`, `/settings`, `/login`, `/register`). |

---

## 2. Hosted Web Layer vs. Local/Self-Hosted Runtime

| Capability | Hosted Web (Vercel + Neon PostgreSQL) | Local / Self-Hosted Workstation |
|---|---|---|
| Next.js 15 Control Center | Yes | Yes |
| FastAPI REST APIs & Auth | Yes (`ENVIRONMENT=staging`) | Yes |
| Persistent DB (`User`, `UserMemory`, `CalendarEvent`, `ScheduledAction`, `Household`) | Yes (Neon PostgreSQL) | Yes (PostgreSQL / SQLite) |
| Local `qwen3:4b-instruct` (Ollama, Quadro P3200 6 GB) | No (use optional `GEMINI_API_KEY`) | Yes (`OLLAMA_ENABLED=true`) |
| Local Neural ASR/TTS (`faster-whisper`, `piper-tts`, `mms-tts-mar`) | No (excluded to stay < 500 MB; uses browser Web Speech / `HF_TOKEN`) | Yes (CPU `int8`/ONNX, `0 MB` GPU VRAM) |
| Continuous 5 s Background Scheduler & Always-On Wake Word | No (serverless request-scoped; manual `/scheduler/tick` works) | Yes (`_local_scheduler_loop` in `main.py`) |
| Physical MQTT Broker (Mosquitto) & ESP32 Nodes | No | Yes |

---

## 3. Operational & Migration Notes

- **Alembic Head (`f6a8e219d3e4`):** The latest schema migration resides in `backend/alembic/versions/f6a8e219d3e4_add_memory_calendar_schedule_households.py` with `revision = "f6a8e219d3e4"` (`down_revision = "e5f7a318b9c2"`). Note the `b219` vs `e219` character difference between filename and revision ID — do not alter `revision` on already-stamped databases.
- **Local Voice ASR Fallback (`asr_adapter.py` & `voice-capture.ts`):** When running locally (`not VERCEL`), `LocalFallbackASRAdapter` automatically delegates raw microphone audio frames to `FasterWhisperLocalASRAdapter` (`int8` CPU, `0 MB` VRAM) even when `HF_TOKEN` is unset. On Vercel Serverless (`VERCEL=1`), `asr_model_unconfigured` is still returned cleanly if `HF_TOKEN` is absent. Frontend `startDualEngineVoiceCapture` also enforces a 10 s `speechWatchdog` timeout so `SpeechRecognition` never stalls indefinitely.
