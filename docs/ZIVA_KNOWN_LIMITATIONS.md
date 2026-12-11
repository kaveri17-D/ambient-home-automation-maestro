# Ziva — Known Limitations & Staging Architecture Notes

**Applies To:** Vercel Cloud Staging (`ENVIRONMENT=staging`, Neon PostgreSQL `neondb`, Gemini `gemini-3.5-flash-lite`)  
**Last Updated:** 2026-12-11

---

## 1. Vercel Serverless Runtime Boundaries (Expected Behavior)

1. **Background Loops Disabled on Vercel (`VERCEL=1`):**
   - `SIMULATOR_ENABLED_ON_STARTUP` and `MQTT_ENABLED` default to `false` on Vercel (`backend/app/core/config.py`).
   - Calling `POST /api/v1/simulator/toggle` starts an in-memory asyncio loop inside the handling serverless worker only; Vercel serverless functions do not guarantee persistent background daemon ticks across frozen/recycled workers.
   - Manual simulator actions (`trigger-event`, `sensor-override`, `device-connectivity`, manual `POST /api/v1/sensors/{id}/readings`) write directly to Neon PostgreSQL and work reliably across requests.
   - Simulator `_manual_overrides` live in process memory and are not shared across separate Vercel containers.
2. **In-Memory Redis & Usage Tracker Fallback:**
   - Because no external cloud Redis (`REDIS_URL`, e.g., Upstash) is provisioned, `redis_manager` falls back to per-container memory (`health.services.redis: "fallback_memory"`).
   - `AIUsageTracker` (`AI_DAILY_REQUEST_LIMIT=40`) is likewise per-container in memory rather than globally synchronized across all Vercel serverless workers.
3. **WebSocket Connections on Vercel Fluid Compute:**
   - `/ws/live` and `/ws/voice` support authenticated `101 Switching Protocols` handshakes (`Sec-WebSocket-Protocol: ziva.bearer.<jwt>`), bounded by Vercel's `maxDuration: 300` seconds.
   - The frontend automatically falls back to REST (`/api/v1/ai/chat`, polling/refresh) if WebSockets disconnect or fail, and broadcasts across separate serverless containers require external Redis pub/sub.

---

## 2. Cloud vs. Local Workstation Separation

1. **Ollama (`qwen3:4b-instruct`):** Runs exclusively on the developer workstation (`OLLAMA_ENABLED` auto-disabled when `VERCEL=1`). Cloud Preview honestly reports `ollama.available: false`. Selecting `Mode: Local Only` on the cloud Preview URL will cleanly surface unavailable-provider errors rather than accessing the laptop.
2. **Physical ESP32 Hardware & Mosquitto MQTT:** Cloud Staging (`mqtt: disconnected`) cannot connect to local `localhost:1883` Mosquitto brokers or physical ESP32 devices. Physical hardware control requires a publicly reachable MQTT broker with TLS or local execution.
3. **Server-Side Audio Transcription (`HF_TOKEN`):** `HF_TOKEN` is configured on Production only, so Preview reports `ziva_asr: "fallback"`. Voice input works in browsers supporting the native Web Speech API (Chrome/Edge); the MediaRecorder server upload fallback requires `HF_TOKEN` to transcribe audio server-side.
4. **Spoken TTS Audio (`espeak-ng`):** Not installed inside Vercel's Python runtime; `ZivaSpeechPanel` uses browser `window.speechSynthesis` when clicking **Speak**.

---

## 3. Access & Feature Scope Notes

1. **Vercel Deployment Protection:** All Preview URLs require signing in to Vercel under team `kaveri-d` in your browser before UI pages or un-proxied browser APIs load.
2. **Productivity Timers & Alarms:** Alarms and timers persist in Neon PostgreSQL (`ziva_alarms`, `ziva_timers`), and elapsed running timers transition to `completed` when queried, but cloud staging does not run background cron push notifications when alarms trigger.
3. **Dashboard Quick Bar (`VoiceCommandBar`) vs. Ziva Studio (`/ai`):** The dashboard bottom `VoiceCommandBar` intentionally invokes the 8-agent LangGraph endpoint (`/api/v1/ai/command`), while the `/ai` page (`ZivaSpeechPanel`) runs full multi-turn conversational Gemini/tool execution (`/api/v1/ai/chat` + `/ws/voice`).
4. **Deferred Minor UI Enhancements (Non-Blocking):** Room metadata rename (`name`/`floor`/`room_type`), device metadata edit (`PATCH /devices/{id}`), automation rule edit modal / multi-condition builder (`time_range`/`device_state`), and `VoicePreference` dataset consent toggles exist at the API layer and can be added in a future Stage 7 UI pass without schema changes.
