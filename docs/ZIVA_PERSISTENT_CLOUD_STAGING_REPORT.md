# Ziva — Persistent Cloud Staging Verification Report

**Date:** 2026-12-11  
**Final Status:** **`STAGING_DEPLOYED_AND_VERIFIED`**

---

## 1. Deployment & Repository Identity

- **GitHub Repository:** `kaveri17-D/ambient-home-automation-maestro` (`main`)
- **Commit Deployed:** `c3a0363fab56cc18a9b4115980cfbb3478008ddf` (`fix(staging): enforce cloud PostgreSQL, serverless NullPool/SSL, and branch CORS in staging`)
- **Vercel Project:** `kaveri-d/ambient-home-automation-maestro` (`prj_tFAJJj3zr5jGRKz8QtBEVpI9a9se`)
- **Preview Deployment ID:** `dpl_9b9GahxDiGxKGavZoDEyi6BqimZn` (`readyState: READY`, `target: null`)
- **Preview URL:** `https://ambient-home-automation-maestro-48jk4ba2s-kaveri-d.vercel.app`
- **Production Status:** **Untouched** (`vercel --prod` not executed; no DNS or billing modifications)
- **Bundle Exclusion:** `.vercelignore` excludes `.env`, `.env.*`, `**/.env`, and `**/.env.*` while preserving `*.example`.

---

## 2. Database & Migration Verification (Neon PostgreSQL)

- **Neon Organization:** `org-falling-truth-40035300`
- **Neon Project:** `solitary-flower-33345536` (`my-neon-project`, `free_v3`, AWS Asia Pacific 1 Singapore `aws-ap-southeast-1`)
- **Neon Branch & Database:** `br-small-dust-bihhfmx2`, DB `neondb`, PostgreSQL `18.7`
- **Pooled Endpoint Host:** `ep-spring-lake-bizd90zh-pooler.c-5.ap-southeast-1.aws.neon.tech` (`sslmode=require&channel_binding=require`, serverless `NullPool` enabled)
- **Pre-Migration Check:** Confirmed empty staging database (`Tables BEFORE migration: []`, `written_data_bytes: 0`).
- **Alembic Upgrade:** `63cd4eb2415d -> 931536594ddc -> ca2f4fc6f2f8 -> d4a8e219c0f1 (head)`.
- **Verified Tables (18):** `agent_interactions`, `alembic_version`, `automation_executions`, `automation_rules`, `device_events`, `devices`, `notifications`, `rooms`, `sensor_readings`, `sensors`, `users`, `voice_preferences`, `voice_sessions`, `voice_turns`, `ziva_alarms`, `ziva_reminders`, `ziva_tasks`, `ziva_timers`.
- **Persistence Verified Across Requests & Directly in Neon SQL:**
  - `Living Room` (`id: 1`), `Living Room Light` (`id: 1`), and `Front Door Lock` (`id: 2`) created via Preview API persisted across separate HTTP logins (`RE-LOGIN A: HTTP/2 200`) and matched direct Neon queries (`NEON USERS: [(1, 'Ziva Stage User A'), (2, 'Ziva Stage User B')]`, `NEON DEVICES: [(1, 'Living Room Light', True, {'brightness': 75}), (2, 'Front Door Lock', False, {})]`, `NEON VOICE_TURNS COUNT: 6`).

---

## 3. Environment Variable Names & Scopes (Zero Values Exposed)

| Name | Type | Scope | Notes |
| --- | --- | --- | --- |
| `DATABASE_URL` | `Secret` | `Preview` only | Neon pooled PostgreSQL URI with SSL |
| `GEMINI_API_KEY` | `Secret` | `Preview` only | Free-tier rotated key (also synced to local `backend/.env`) |
| `JWT_SECRET_KEY` | `Secret` | `Preview` only | 32-byte random hex secret (separate from Production) |
| `ENVIRONMENT` | `Config` | `Preview` only | `staging` |
| `GEMINI_ENABLED` | `Config` | `Preview` only | `true` |
| `GEMINI_MODEL` | `Config` | `Preview` only | `gemini-3.5-flash-lite` |
| `AI_PRIMARY_PROVIDER` | `Config` | `Preview` only | `gemini` |
| `AI_ALLOW_PAID_MODELS` | `Config` | `Preview` only | `false` |
| `AI_DAILY_REQUEST_LIMIT` | `Config` | `Preview` only | `40` |
| `HF_TOKEN`, `JWT_SECRET_KEY`, `NEXT_PUBLIC_APP_NAME` | `Secret` / `Config` | `Production` only | **Untouched** |

---

## 4. Post-Deployment Validation Results (`dpl_9b9GahxDiGxKGavZoDEyi6BqimZn`)

### A. System Health & Frontend Routes (`vercel curl`)
- `GET /health` -> `HTTP/2 200`:
  - `environment`: `"staging"`
  - `status`: `"ok"`
  - `services`: `database: "connected"`, `redis: "fallback_memory"`, `mqtt: "disconnected"`, `simulator: "stopped"`, `ai_gemini: "configured"`, `ai_primary_provider: "gemini"`, `ziva_voice: "hybrid"`, `ziva_asr: "fallback"`
- Frontend routes `/`, `/login`, `/register`, `/rooms`, `/devices`, `/automations`, `/ai`, `/settings` -> all returned `HTTP/2 200`.

### B. AI Provider Status & Local Separation
- `GET /api/v1/ai/providers/status` -> `HTTP/2 200`:
  - `gemini`: `configured: true`, `available: true`, `model: "gemini-3.5-flash-lite"`
  - `openrouter`: `configured: false`, `available: false`
  - `ollama`: `configured: false`, `available: false` *(workstation Ollama cleanly excluded from cloud)*
  - `deterministic`: `configured: true`, `available: true`
  - `allow_paid_models: false`, `daily_request_limit: 40`

### C. Gemini Live Inference, Multilingual & Tool Execution (`/api/v1/ai/chat`)
- **English:** `provider_used: "gemini:gemini-3.5-flash-lite"`, `used_remote_llm: true`, `detected_language: "en-IN"`, `latency_ms: 11256` -> natural English introduction.
- **Hindi:** `provider_used: "gemini:gemini-3.5-flash-lite"`, `used_remote_llm: true`, `detected_language: "hi-IN"`, `latency_ms: 6820` -> natural Hindi explanation.
- **Marathi:** `provider_used: "gemini:gemini-3.5-flash-lite"`, `used_remote_llm: true`, `detected_language: "mr-IN"`, `latency_ms: 4115` -> accurately read live `65%` brightness state from Neon in Marathi.
- **Smart-Home Tool Control (`"Set the living room light brightness to 40 percent."` / `"Set the living room light brightness to 75 percent in English."`):**
  - Invoked `set_brightness` tool (`status: "ok"`, `used_remote_llm: true`, `intent: "device_control"`, `latency_ms: 8355`).
  - Re-read `GET /api/v1/devices` confirmed `Living Room Light` `is_on: True`, `state_payload: {"brightness": 75}`.
- **No Unexpected Deterministic Fallback:** All tested AI turns routed directly through `gemini:gemini-3.5-flash-lite` (`used_remote_llm: true`).

### D. Security, Auth, CORS, WebSockets & Isolation
- **Unauthenticated Rejection:** `GET` on `/api/v1/rooms`, `/api/v1/devices`, `/api/v1/auth/me`, `/api/v1/ai/providers/status` all returned `HTTP/2 401`.
- **Auth Lifecycle:** `POST /api/v1/auth/register` (`201`), `POST /api/v1/auth/login` (`200`), bad password (`401`), `GET /api/v1/auth/me` (`200`).
- **CORS:** Allowed origin `https://ambient-home-automation-maestro-48jk4ba2s-kaveri-d.vercel.app` returned `access-control-allow-origin` + `access-control-allow-credentials: true`; `https://evil.example.com` returned `HTTP/2 400` with zero `access-control-allow-origin` headers.
- **Unlock Safety:** `"Unlock my front door."` returned `intent: "confirmation_required"`, `confirmation_required: true`, `used_remote_llm: true`; `Front Door Lock` (`id: 2`) remained `is_on: false` in Neon.
- **Cross-User Isolation:** `User B` (`id: 2`) received `[]` for `GET /api/v1/rooms` and `GET /api/v1/devices`, and `HTTP/2 404 {"detail":"Device not found."}` on `POST /api/v1/devices/1/control`.
- **WebSockets:** `/ws/live` and `/ws/voice` rejected unauthenticated HTTP/1.1 upgrades (`HTTP/1.1 403 Forbidden`), and accepted authenticated upgrades (`HTTP/1.1 101 Switching Protocols` with `Sec-WebSocket-Protocol: ziva.bearer.<jwt>`), emitting `simulator_status` and `voice_session_ready` JSON frames respectively.

---

## 5. Known Limitations & Post-Setup Security Hygiene

1. **Vercel Deployment Protection Enabled:** Unauthenticated browser requests to the Preview URL redirect to Vercel SSO (`Log in to Vercel`). Sign into `vercel.com` under team `kaveri-d` in your browser before running manual tests.
2. **Serverless Background Workers Disabled:** On Vercel (`VERCEL=1`), `redis: fallback_memory`, `mqtt: disconnected`, and `simulator: stopped` are expected; physical ESP32/MQTT hardware and local Ollama (`qwen3:4b-instruct`) are workstation-only.
3. **Preview Audio Transcription (`HF_TOKEN`):** `HF_TOKEN` is currently set on `Production` only, so Preview server-side Whisper fallback reports `ziva_asr: fallback` (browser Web Speech API works in supported browsers).
4. **Tool-Call Latency on Vercel Serverless:** One multi-step Gemini + tool call + Neon turn exceeded a `45 s` client timeout (completing DB mutation server-side; follow-up turn completed in `8.35 s`). Interactive browser usage has a `300 s` function limit.
5. **Credential Rotation Hygiene:** Now that staging is verified with the replacement key, revoke the compromised key `Gemini API Key 5` (`...YoUA`) inside Google AI Studio (`https://aistudio.google.com/app/api-keys`). *(Optional: rotate the replacement key once more directly in Google AI Studio -> Vercel Preview Settings -> local `backend/.env` since it was pasted in chat.)*
