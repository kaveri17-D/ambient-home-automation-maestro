# Ziva (built on Ambient) — Voice Architecture (`VOICE_ARCHITECTURE.md`)

**Status:** Stage 0 Planning Deliverable (No implementation started)  
**Baseline Commit:** `b80aa91` (`main` / `origin/main`)  
**Scope:** Extend the committed Ambient Home Automation Maestro system into a multilingual, voice-first Indian smart home assistant while preserving all existing REST APIs, WebSocket isolation, LangGraph agents, MQTT bridge, simulator, database schema, and frontend pages.

---

## 1. Audited Baseline Integration Points

Inspection of the committed codebase establishes the exact seams where the Ziva voice subsystem integrates without rewriting or breaking existing functionality:

| Existing Module | Verified Symbol / Route | Role in Ziva Voice Integration |
|---|---|---|
| `backend/app/main.py` | `app`, `lifespan`, `live_websocket` (`/ws/live`) | Registers the new `/api/v1/voice/*` router and `/ws/voice` WebSocket endpoint; reuses JWT + active `User` validation (`decode_access_token` + `Depends(get_db)` + `code=1008` rejection) and lifespan startup/shutdown hooks. |
| `backend/app/core/ws_manager.py` | `WebSocketManager`, `ws_manager` | Enforces `dict[WebSocket, int]` (`user_id`) isolation; `/ws/voice` uses a dedicated user-scoped voice connection registry following the exact same `user_id` scoping contract. |
| `backend/app/api/deps.py` | `get_current_user`, `get_owned_room`, `get_owned_device`, `get_owned_sensor`, `get_owned_rule` | Provides authentication and tenant ownership guards for all voice-triggered smart home tool calls. |
| `backend/app/agents/maestro_graph.py` | `run_maestro_command`, `MaestroState`, 8 LangGraph nodes | Preserved intact (`SupervisorAgent`, `MemoryAgent`, `WeatherAgent`, `PlannerAgent`, `SafetyMonitoringAgent`, `EnergyOptimizationAgent`, `DeviceAgent`, `NotificationAgent`). The voice conversation/tool router delegates validated smart home intents to these agents/services rather than bypassing them. |
| `backend/app/services/device_service.py` | `control_device` | Single authorized execution path for device state updates (`DeviceEvent` logging, Redis caching, MQTT publishing, user-scoped `ws_manager.broadcast`). |
| `backend/app/services/automation_engine.py` | `evaluate_automations`, `run_rule_manually` | Preserved user-scoped rule evaluation (`user_id=room.user_id`) with cooldowns, manual override protection, and conflict handling; voice routine creation writes validated `AutomationRule` records. |
| `backend/app/iot/mqtt_bridge.py` & `simulator.py` | `mqtt_bridge`, `iot_simulator` | Voice commands execute identically against simulated devices (`iot_simulator`) and ESP32 MQTT nodes (`mqtt_bridge`) through `control_device()`. |
| `backend/app/models/domain.py` | `User`, `Room`, `Device`, `Sensor`, `AutomationRule`, `AgentInteraction`, `Notification` | Existing 10-table PostgreSQL schema remains untouched; Additive Alembic migrations add voice preferences, voice session metadata, and multi-turn conversation state tables. |
| `frontend/src/components/maestro/voice-command-bar.tsx` | `VoiceCommandBar` | Currently uses browser `SpeechRecognition` (`en-US`) posting to `POST /api/v1/ai/command`. Stage 1+ replaces/enhances this UI with streaming mic capture, live `/ws/voice` status, multilingual transcripts, TTS audio playback, and language selector without removing existing dashboard pages. |
| `docker-compose.yml` & `deployment/` | `postgres`, `redis`, `mosquitto`, `backend`, `frontend` | Existing services remain intact; Stage 2+ adds an optional isolated GPU/cloud `voice-inference` profile or external inference endpoint config (`VOICE_ASR_URL`, `VOICE_LLM_URL`, `VOICE_TTS_URL`) so local 6 GB VRAM (Quadro P3200) is never overloaded. |

---

## 2. Target Modular Voice Subsystem Layout

All new backend voice logic lives in a dedicated `backend/app/voice/` package with adapter interfaces so ASR, LLM, TTS, VAD, and wake-word backends can be benchmarked and swapped without modifying API routes or core services:

```text
backend/app/
├── voice/
│   ├── __init__.py
│   ├── audio_capture/        # Chunk framing, PCM16/WebM normalization, buffer windowing
│   ├── vad/                  # Voice Activity Detection adapter (Silero VAD local)
│   ├── wake_word/            # Custom "Hey Ziva" detector adapter (openWakeWord-compatible)
│   ├── speech_recognition/   # ASR adapter interface (IndicConformer / IndicTranscribe / fallback)
│   ├── language_detection/   # Spoken + Romanized text language & code-switch detector
│   ├── dialect_detection/    # Regional dialect classifier & hint extractor (Marathi / Hindi)
│   ├── conversation/         # Multi-turn context, pronoun/room resolution ("ab fan bhi"), TTL memory
│   ├── llm/                  # Multilingual LLM adapter (Dhee Qwen3 Indic / Qwen3 / Gemini / rule fallback)
│   ├── tool_router/          # Structured JSON tool-call validator -> Device/Room/Automation/Assistant tools
│   ├── text_to_speech/       # TTS adapter (Indic-Speak / Maya 2 Native / IndicF5)
│   └── voice_session.py      # Orchestrates session lifecycle, barge-in cancellation, hybrid routing
├── agents/                   # Existing 8 LangGraph agents (preserved)
├── api/v1/                   # Existing routers + new voice.py router
├── core/                     # Existing config, security, database, redis, ws_manager
├── iot/                      # Existing mqtt_bridge + per-user iot_simulator
├── models/                   # Existing ORM models + additive voice tables
└── services/                 # Existing device, sensor, automation, notification services
```

Additional planned directories:
- `frontend/src/components/voice-assistant/` — Audio capture hook (`AudioWorklet`/MediaRecorder), waveform/listening state indicator, wake-word standby toggle, barge-in audio player, and language/voice settings panel.
- `hardware/voice_satellite/` — Phase 8 ESP32 I2S microphone + I2S DAC/speaker satellite firmware and WebSocket/MQTT audio protocol spec.
- `docs/` — Stage 0 architecture, multilingual, model selection, roadmap, and test plan documents.

---

## 3. End-to-End Voice Pipeline & Operating Modes

```text
[User Speaks]
   │
   ▼
[Local Audio Capture] ──► [Wake-Word Engine: "Hey Ziva" / "अरे ज़ीवा"] (Local-only, zero cloud audio)
   │ (Triggered)
   ▼
[Local VAD (Silero VAD)] ──► Buffers speech until end-of-utterance pause (supports barge-in cancel)
   │
   ▼
[WS /ws/voice or POST /api/v1/voice/transcribe] (JWT Authenticated, User-Scoped)
   │
   ├──► [ASR Adapter] (IndicConformer / IndicTranscribe) ──► Preserves raw transcript + script
   ├──► [Language + Code-Switch + Dialect Detector] ──► e.g. hi-en (Hinglish), mr-IN (Puneri/Varhadi)
   │
   ▼
[Conversation Manager + Memory] ──► Resolves active room/device context from prior turn
   │
   ▼
[Ziva Multilingual LLM / Hybrid Router]
   ├──► Smart Home Intent ──► [Validated Tool Router] ──► Existing 8 Agents / device_service / automation_engine
   ├──► Personal Assistant ──► Reminders, Timers, Alarms, Calendar (user-scoped DB + scheduler)
   └──► General / Weather  ──► WeatherAgent / Multilingual response
   │
   ▼
[Response Generator (Same Language / User Preference)]
   │
   ▼
[TTS Adapter] (Indic-Speak / Maya 2 Native streaming) ──► [Audio Stream to Client / Satellite Speaker]
```

### 3.1 Three Operating Modes (Hybrid Default)
1. **Cloud Mode:** Remote GPU inference endpoints for ASR, LLM (`Dhee Qwen3 Indic` / `Qwen3` / `Gemini`), and streaming TTS for highest conversational fluency.
2. **Local Mode (Offline Resilient):** Local wake-word + Silero VAD + lightweight local ASR / deterministic multilingual command parser (`"Ziva, light band kar"`, `"पंख़ा बंद कर"`) executing directly against local FastAPI + Mosquitto MQTT even when WAN/internet is down.
3. **Hybrid Mode (Default Target):** Wake-word and VAD always execute locally (privacy-preserving; continuous mic audio is never streamed to cloud LLMs). Simple/critical smart-home commands resolve locally with minimal latency, while open-ended multilingual conversations and complex routines route to dedicated GPU/cloud inference.

---

## 4. Planned Voice API & WebSocket Surface

| Endpoint | Auth | Purpose |
|---|---|---|
| `POST /api/v1/voice/session` | JWT (`get_current_user`) | Create/resume a user-scoped voice session (`session_id`, operating mode, preferred language). |
| `POST /api/v1/voice/transcribe` | JWT | Accept audio chunk/file, run VAD + ASR + language/dialect detection, return raw + normalized transcript. |
| `POST /api/v1/voice/chat` | JWT | Process text or transcribed utterance through conversation context, LLM/tool router, and existing backend services. |
| `POST /api/v1/voice/speak` | JWT | Synthesize natural speech audio in target Indian language/voice via TTS adapter. |
| `GET /api/v1/voice/languages` | JWT | Return active language & dialect registry with ASR/LLM/TTS capability flags. |
| `GET /api/v1/voice/preferences` | JWT | Fetch user's preferred language, dialect hint, TTS voice, mode (`hybrid`/`local`/`cloud`), and audio retention policy. |
| `PUT /api/v1/voice/preferences` | JWT | Update user voice preferences (validated with Pydantic). |
| `WS /ws/voice` | JWT (`?token=...`) | Bidirectional streaming audio frames, partial transcripts, tool execution notices, TTS audio chunks, and barge-in cancel signals. Enforces identical `user_id` isolation and `code=1008` rejection as `/ws/live`. |

---

## 5. Security, Privacy & Execution Boundaries

1. **Zero Arbitrary Execution:** The LLM outputs structured tool intents (`{tool_name, arguments}`) validated via Pydantic schemas and resolved exclusively through `get_owned_room`, `get_owned_device`, `get_owned_sensor`, `control_device`, and `AutomationRule` services. The LLM never receives raw SQL or raw MQTT publish access.
2. **Sensitive Action Confirmation:** High-impact actions (`lock` unlock, `alarm` disarm, deleting automation rules, or granting location permission for arrival routines) require explicit two-turn confirmation in the active voice session.
3. **Audio Privacy by Default:**
   - Continuous wake-word and VAD run locally; audio is only transmitted to ASR after wake-word or explicit push-to-talk trigger.
   - Raw audio buffers are held transiently in memory and **never persisted permanently by default** (`store_audio_samples = False` unless a user opts in with explicit consent for dialect evaluation).
4. **Cross-User Isolation:** Voice sessions, conversation context, reminders/timers, and `/ws/voice` streams are strictly partitioned by `user_id`.

---

## 6. Hosting & Compute Topology (Respecting 6 GB VRAM Constraint)

On the development workstation's Dell Precision Quadro P3200 (6 GB VRAM), running a 4B LLM + 600M ASR + 3B TTS simultaneously in VRAM will OOM. The adapter layer enforces separation:
- **Always Local (CPU / Edge):** Audio capture, custom `"Hey Ziva"` wake-word detector, Silero VAD, deterministic offline command parser, FastAPI backend, Mosquitto MQTT, PostgreSQL, Redis.
- **Dedicated Inference Services (Cloud GPU or External Model Server):** ASR (`IndicConformer` / `IndicTranscribe`), Multilingual LLM (`Dhee-NxtGen-Qwen3-Indic 4B` / `Qwen3`), and TTS (`Indic-Speak` / `Maya 2 Native`), connected via configurable HTTP/gRPC inference URLs in `.env`.
