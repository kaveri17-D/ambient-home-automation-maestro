# Ziva Core Software Reliability Completion Report

## 1. Git Baseline & Final Commits
- **Initial Git Commit (Sprint Start):** `3bbcb4b` (`chore(vercel): exclude firmware and .pio build artifacts from Vercel bundle`)
- **Verified Code & Test Commit:** `f095746` (`feat(reliability): harden LLM tool semantics, voice WS lifecycle, memory updates, and Redis/MQTT health`)
- **Repository:** `https://github.com/kaveri17-D/ambient-home-automation-maestro` (`main` synced with `origin/main`)

## 2. Vercel Preview Deployment (Production Untouched)
- **Deployment ID:** `dpl_8AZ7xmtDC7wFZTqntxWRAv278wdh` (`readyState: READY`, `target: preview`)
- **Deployment URL:** `https://ambient-home-automation-maestro-fjpnr1mp4-kaveri-d.vercel.app`
- **Stable Preview Alias:** `https://ambient-home-automation-maestro-git-main-kaveri-d.vercel.app`
- **Production Status:** Untouched (`vercel --prod` was never run; Production env vars and domain were not modified).

## 3. Modified Files & Rationale
- [backend/app/ai/conversation_engine.py](file:///home/system/Desktop/AMBIENT/backend/app/ai/conversation_engine.py): Refined system prompt rules so explicit read/status/sensor/memory queries invoke `get_rooms`, `get_devices`, `get_sensor_readings`, and `get_memories`, binary ON/OFF commands use `control_device`, language switch requests invoke `set_response_language`, and new vs existing memory updates use `save_memory` vs `update_memory`.
- [backend/app/ai/tool_registry.py](file:///home/system/Desktop/AMBIENT/backend/app/ai/tool_registry.py): Updated `UpdateMemoryArgs` to accept `memory_id` or `memory_key`, disambiguated `save_memory` vs `update_memory` and `control_device` vs `set_fan_speed` descriptions, and expanded `_QUERY_HINTS` and memory keywords in `select_tools_for_turn`.
- [backend/app/ai/tool_executor.py](file:///home/system/Desktop/AMBIENT/backend/app/ai/tool_executor.py): Added `memory_key` fallback upsert in `update_memory` when `memory_id` is omitted.
- [backend/app/core/redis_client.py](file:///home/system/Desktop/AMBIENT/backend/app/core/redis_client.py): Added `socket_timeout=2.0`, `retry_on_timeout=True`, `health_check_interval=30`, `max_connections=20`, credential redaction (`_redact_redis_url`), bounded reconnect cooldown in `ping()`, TTL enforcement in `_memory_cache`, and `health_label()` (`managed_connected` / `local_connected` / `fallback_memory`).
- [backend/app/main.py](file:///home/system/Desktop/AMBIENT/backend/app/main.py): Updated `/health` to report `managed_connected` / `local_connected` / `fallback_memory` for Redis and `managed_connected` / `local_connected` / `disconnected` for MQTT; hardened `/ws/voice` with `_WS_MAX_TEXT_FRAME_BYTES` (`131072`), per-connection rate limiting (`25` msgs / `10s`), and `client_turn_id` per-user idempotency cache (`120s` TTL).
- [frontend/src/components/voice-assistant/ziva-speech-panel.tsx](file:///home/system/Desktop/AMBIENT/frontend/src/components/voice-assistant/ziva-speech-panel.tsx): Replaced raw `wsOpen` boolean with explicit `wsState` (`connecting` / `ready` / `reconnecting` / `fallback_http`), added `waitForWsReady(1500ms)`, `client_turn_id`, automatic observable HTTP fallback on mid-turn disconnect, `25s` keepalive `ping`, exponential backoff reconnect, and `visibilitychange` / `online` recovery listeners.
- [backend/tests/test_core_reliability_p0_p1.py](file:///home/system/Desktop/AMBIENT/backend/tests/test_core_reliability_p0_p1.py): Added 5 integration tests covering `/ws/voice` idempotency/ping/frame-size limits, `update_memory` by `memory_key` + cross-user isolation, `confirmed=True` lock bypass rejection, Redis health labels + local Redis round-trip, and concurrent multi-user device isolation.

## 4. LLM Baseline vs Final Scores & Regression Outcomes
- **Qwen3 4B Instruct (`ollama:qwen3:4b-instruct`):**
  - Baseline 60-case live evaluation ([live_60_ollama_v2.json](file:///home/system/Desktop/AMBIENT/backend/tests/llm_evaluation/live_60_ollama_v2.json)): `52/60 (86.7%)`, `avg_latency_ms=13907ms` (`A:6/6, B:6/6, C:6/6, D_hindi:4/6, E_marathi:2/6, F_hinglish:6/6, G_english:6/6, H_persistent_memory:4/6, I:6/6, J:6/6`).
  - Targeted 6-case regression after fixes ([live_qwen3_regression_6_v2.json](file:///home/system/Desktop/AMBIENT/backend/tests/llm_evaluation/live_qwen3_regression_6_v2.json)): **`5/6` fixed**:
    - `D-05` (`get_devices`): **PASS** (`['get_devices']`)
    - `E-02` (`control_device` vs `set_fan_speed`): **PASS** (`['control_device']`)
    - `E-06` (`set_response_language`): **PASS** (`['set_response_language']`)
    - `H-02` (`get_memories`): **PASS** (`['get_memories']`)
    - `H-03` (`update_memory`): **PASS** (`['update_memory']`)
    - `E-05` (`get_sensor_readings` in Marathi): **FAIL** (`tools=[]` — answered from injected `LIVE AUTHENTICATED HOME CONTEXT`).
- **Gemini (`gemini-3.5-flash-lite`):**
  - Baseline 30-case paced live evaluation ([live_30_gemini_paced.json](file:///home/system/Desktop/AMBIENT/backend/tests/llm_evaluation/live_30_gemini_paced.json)): `26/30 (86.7%)`, `avg_latency_ms=5721ms`, zero 429 failures.
  - Targeted 4-case regression after fixes ([live_gemini_regression_4_v2.json](file:///home/system/Desktop/AMBIENT/backend/tests/llm_evaluation/live_gemini_regression_4_v2.json)): **`3/4` fixed**:
    - `G-01` (`get_sensor_readings`): **PASS** (`['get_sensor_readings']`)
    - `G-02` (`get_rooms`): **PASS** (`['get_rooms']`)
    - `H-02` (`get_memories`): **PASS** (`['get_memories']`)
    - `H-03` (`update_memory`): **FAIL** (`['get_memories', 'save_memory']` — `get_memories` returned empty on fresh DB so Gemini called `save_memory` to create the new preference).

## 5. ASR Baseline vs Final Results
- Sequential identical-WAV benchmark (`espeak-ng` EN/HI/MR):
  - `faster-whisper-small` (CPU `int8`): `sem_acc=3/6`, `avg_wer=0.55`, `avg_cer=0.268`, `avg_ms=9172ms`, `fails=0`, `peak_rss_mb=1301.0 MB`.
  - `deepdml/faster-whisper-large-v3-turbo-ct2` (CPU `int8`): `sem_acc=2/6`, `avg_wer=0.822`, `avg_cer=0.488`, `avg_ms=15693ms`, `fails=0`, `peak_rss_mb=3526.6 MB`.
- Kept `faster-whisper-small` as default local CPU ASR with language-specific `initial_prompt` (English-only prompt for `en-IN` eliminated Devanagari hallucination) and phonetic normalization in [detector.py](file:///home/system/Desktop/AMBIENT/backend/app/voice/language_detection/detector.py).
- Status: **PARTIAL** — synthetic `espeak-ng` benchmark shows phonetic drift on Marathi/Hindi (`WER 0.50–1.00`); real human microphone recordings across regional accents remain unverified without physical mic input.

## 6. WebSocket Reliability Test Results
- Automated: `test_ws_voice_idempotency_ping_and_frame_limits` **PASSED** (verified `voice_session_ready`, `ping`/`pong`, `>128 KB` text frame rejection, and `client_turn_id` replay returning cached `voice_reply` without re-mutating device state).
- Live Preview (`/ai` on `https://ambient-home-automation-maestro-git-main-kaveri-d.vercel.app`): Immediate submission of `"turn on the living room light"` transitioned cleanly through `"HTTP Fallback Active"` (`POST /api/v1/ai/chat` HTTP `200`) to `"Voice WS Connected"` and executed `control_device (ok)` on the first attempt without the `"Voice WebSocket disconnected mid-turn"` error.

## 7. Memory CRUD, Persistence & Multi-User Isolation
- `test_memory_update_by_key_and_cross_user_isolation` **PASSED** (`save_or_update_memory`, `update_memory` via `memory_key`, and User B denial on User A's memory ID).
- `test_ziva_completion.py::test_persistent_memory_crud_tool_injection_and_isolation` **PASSED**.
- `test_concurrent_multi_user_device_isolation` **PASSED** (User B received 403/404 on User A's device control and `[]` on `/devices`).

## 8. Redis & MQTT Infrastructure & Health Status
- **Local Integration (Workstation):** Connected to real local Redis (`redis://localhost:6380/0`, `health_label() == "local_connected"`) and local MQTT (`localhost:1883`, `MQTT connected and subscribed to ambient/#`) during backend pytest runs.
- **Vercel Preview (`/health`):** `{"database": "connected", "redis": "fallback_memory", "mqtt": "disconnected"}` — **BLOCKED BY EXTERNAL DEPENDENCY** for managed cloud Redis (Upstash `REDIS_URL`) and managed cloud MQTT (`MQTT_BROKER_HOST` / TLS credentials), as no external managed credentials are provisioned in Vercel Preview.

## 9. Automation, Security & Fault-Injection Regression
- `test_lock_confirmation_cannot_be_bypassed_by_llm_confirmed_flag` **PASSED** (LLM `confirmed=True` cannot bypass `confirmation_required`).
- `test_security_and_reliability.py`, `test_hardware_platform.py`, `test_llm_certification.py`, `test_cross_stage_e2e.py`, `test_ziva_completion.py`, `test_ziva_stage6_local_llm.py` **ALL PASSED**.

## 10. Backend, Frontend & Browser Smoke Results
- **Backend:** `.venv/bin/ruff check .` -> `All checks passed!`; `PYTHONPATH=. .venv/bin/pytest -v` -> **`90 passed, 3 skipped, 4 warnings in 54.70s`** (the 3 skipped are opt-in live external provider smoke tests in `test_ziva_ai_live_smoke.py`).
- **Frontend:** `npm audit` (including `devDependencies`) -> **`0 vulnerabilities`**; `npx tsc --noEmit` -> `0 errors`; `npm run lint` -> `0 errors` (`16 warnings`); `npm run build` -> `15/15` static routes compiled (`Next.js 16.5.1 Turbopack`).
- **Live Preview Browser Smoke (`f7b81bb5-ec03-49eb-969f-88d88b41a4ee`):** Verified `/register`, `/login`, `/`, `/ai`, `/integrations`, `/settings` with `0` uncaught console errors and `0` HTTP `>= 400` responses.

## 11. External Dependencies & Remaining Physical Hardware
- **External Dependencies (Blocked):**
  1. Managed Cloud Redis (`REDIS_URL`, e.g. Upstash) for Vercel Preview.
  2. Managed Cloud MQTT Broker (`MQTT_BROKER_HOST`, TLS port/credentials, e.g. HiveMQ Cloud / EMQX Cloud) for Vercel Preview.
  3. Google OAuth credentials (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`) — `accounts.google.com` blocked by host browser policy.
- **Physical Hardware Remaining:**
  1. USB-serial flashing and on-device testing of compiled `esp32dev` / `nodemcuv2` firmware on physical ESP32/ESP8266 boards (`NO_USB_SERIAL_HARDWARE`).
  2. Physical Matter, Zigbee, Z-Wave, and BLE device pairing and live actuation.
  3. Live human microphone/speaker voice testing across noisy environments and regional Marathi/Hindi accents.

## 12. Honest Completion Percentages
- **A. Core Software Completion:** **94%** — All 6 P0/P1 software tracks (LLM tool/memory semantics, `/ws/voice` lifecycle + idempotency, memory CRUD + multi-user isolation, Redis/MQTT health distinction + local integration, automation & safety confirmation, security/fault-injection) are implemented and verified (`90` backend tests, `0` npm audit vulns, `Next.js 16.5.1` build, and live Preview browser smoke tests). Deducted 6% for remaining synthetic Marathi ASR phonetic drift (`WER 0.50–1.00`), single Marathi sensor read case (`E-05`), and Gemini `H-03` fresh-DB upsert behavior.
- **B. Real-World Product Completion:** **72%** — Cloud Preview runs with Neon PostgreSQL + Gemini `3.5-flash-lite` + compiled ESP32/ESP8266 firmware, but managed cloud Redis, managed cloud MQTT, live Google OAuth credentials, physical IoT boards/radios, and physical human microphone/speaker validation remain external/hardware blockers.
