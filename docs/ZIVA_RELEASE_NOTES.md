# Ziva Stage 5.1 & Stage 6 — Release Notes

**Release Date:** 2026-12-11  
**Target Branch:** `main` (`https://github.com/kaveri17-D/ambient-home-automation-maestro.git`)  
**Scope:** Stage 5 Conversational Brain & Productivity Tools + Stage 5.1 Live Gemini Validation + Stage 6 Local Open-Weight AI (`Qwen3-4B-Instruct`) & Security Hardening

---

## 1. Milestone Completion Status

### Completed
- **Stage 5 Multi-Provider AI Architecture (`backend/app/ai/`):** Unified `ProviderManager`, `ConversationEngine`, 31 Pydantic-validated tools across Smart Home, Productivity (`ZivaReminder`, `ZivaAlarm`, `ZivaTimer`, `ZivaTask` via Alembic `d4a8e219c0f1`), Conversation, and Information, strict user-scoped ownership, and usage tracking (`AI_ALLOW_PAID_MODELS=false`, `AI_DAILY_REQUEST_LIMIT=40`).
- **Stage 5.1 Live Gemini Cloud AI (`gemini-3.5-flash-lite`):** Live REST validation passed **8 / 8 (`LIVE_VALIDATION_PASSED`)** covering English, Hindi, Romanized Marathi (`detector.py`), English switch with memory, real DB ON / 50% / pronoun OFF tool execution, Gemini 3 `thoughtSignature` + `"role": "user"` `functionResponse` support, and front-door unlock confirmation gating.
- **Stage 6 Local Open-Weight AI (`qwen3:4b-instruct` via Ollama):** Achieved **12 / 12 (`100.0%`, `LOCAL_LLM_OPERATIONAL`)** on local workstation (`Quadro P3200 6 GB VRAM`, CUDA `cuda_v12`), `10,759.8 ms` mean turn latency, `52.89 tok/s` cold eval, integrated through all 8 LangGraph agents (`PlannerAgent`) + 31 validated tools + honest unavailable-provider degradation notices.
- **Confirmation Lifecycle Security Hardening:** Backend ignores any LLM-supplied `confirmed=true` bypass; sensitive actions require server-bound `(user_id, session_uuid, confirmation_id, expires_at=180s)` records, reject cross-user/expired/different-device confirmations, clear pending state after single use, and render bound device confirmation UI + TTS barge-in cancellation in `ZivaSpeechPanel`.

### Partially Completed
- **Indian-Language Voice Pipeline:** Offline `EspeakLocalTTSAdapter` (EN/HI/MR), `FasterWhisperLocalASRAdapter` (`0.0` WER English / simple Hindi; weak Marathi `3.88` CER), and offline WAV -> ASR -> `qwen3:4b-instruct` -> DB -> TTS end-to-end turn verified (`audio_retained=false`).

### Not Implemented / Not Tested in Hardware
- **Neural Indic Speech Models:** Live `ai4bharat/IndicConformerASR` (`indic_conformer_http`), `ai4bharat/IndicF5`, `ai4bharat/indic-parler-tts`, and `maya-research/maya2-native` are **not tested** live (`HF_TOKEN` & dedicated GPU TTS/ASR endpoints unset; `torch` excluded from Vercel bundle).
- **Stage 7 Roadmap:** Full 22-language voice coverage, regional Marathi/Hindi dialects (Varhadi, Malvani, Ahirani, Bhojpuri, Awadhi), and physical ESP32/MQTT production provisioning remain Stage 7 work.

---

## 2. Release Audit Test Summary (Executed 2026-12-11)

- **Backend Ruff:** `All checks passed!`
- **Database Alembic (`sqlite:////tmp/ziva_release_alembic.db`):** Upgraded cleanly `63cd4eb2415d -> d4a8e219c0f1 (head)`
- **App Startup & `/health`:** HTTP `200` (`database: connected`, `redis: connected`, `mqtt: connected`, `simulator: running`, `ai_gemini: configured`)
- **Live Cloud + Local Smoke (`RUN_LIVE_AI_SMOKE=1 OLLAMA_ENABLED=true`):** **`2 passed, 1 skipped`** (`test_live_gemini_smoke PASSED`, `test_live_ollama_smoke PASSED`, `test_live_openrouter_smoke SKIPPED`)
- **Full Backend Pytest Suite:** **`46 passed, 3 skipped`** (`27.18 s`; unit, security, WebSocket, ownership, offline failure, and mocked error tests)
- **Frontend:** `npm run lint` (`0` warnings/errors), `npx tsc --noEmit` (clean), `npm run build` (`14/14` static pages compiled)

---

## 3. Security Improvements & Credential Rotation Advisory

- Backend-enforced unlock/disarm confirmation (`backend_verified_confirmation`), cross-user isolation, secret redaction in `context_manager.py`, zero `.env` or secret tracking in Git (`ZERO_SECRET_LEAKS_VERIFIED`).
- **Manual Rotation Action Recommended:** A Gemini API key previously shared in chat history should be manually revoked/rotated inside Google AI Studio (`https://aistudio.google.com/app/apikey`), updated locally in `/home/system/Desktop/AMBIENT/backend/.env`, and configured in Vercel Staging/Preview environment variables (`GEMINI_API_KEY`). Do not paste keys into source files or chat logs.

---

## 4. Deployment Architecture & Environment Variable Names

- **Vercel Full-Stack Service Layout (`vercel.json`):** Next.js 15 `frontend/` paired with Python FastAPI ASGI (`backend/index.py`, `VERCEL=1`, `maxDuration: 300`) routing `/api/v1/*`, `/ws/*`, `/docs`, `/openapi.json`, and `/health` natively without exposing local workstation Ollama (`OLLAMA_ENABLED` auto-disabled when `VERCEL=1`).

| Scope | Variable Names (Mandatory vs Optional) |
| --- | --- |
| **Frontend (Optional / Same-Origin Default)** | `NEXT_PUBLIC_APP_NAME` (opt), `NEXT_PUBLIC_API_URL` (opt, empty = same-origin `/api/v1`), `NEXT_PUBLIC_WS_URL` (opt, empty = `wss://<host>/ws/...`) |
| **Backend Core & Security** | `ENVIRONMENT` (`staging`/`production` mandatory), `JWT_SECRET_KEY` (mandatory `>= 32` chars in staging/prod), `CORS_ORIGINS` (opt, `VERCEL_URL` auto-added), `SEED_DEMO_PASSWORD` (opt) |
| **Database & Cache** | `DATABASE_URL` (mandatory for persistent staging/prod PostgreSQL; defaults to `/tmp/ambient.db` only for ephemeral preview demos), `REDIS_URL` (opt; in-memory fallback) |
| **Cloud AI (Gemini / OpenRouter)** | `GEMINI_API_KEY` (mandatory for cloud LLM), `GEMINI_ENABLED` (`true`), `GEMINI_MODEL` (`gemini-3.5-flash-lite`), `AI_PRIMARY_PROVIDER` (`gemini`), `AI_ALLOW_PAID_MODELS` (`false`), `AI_DAILY_REQUEST_LIMIT` (`40`), `OPENROUTER_API_KEY` (opt), `OPENROUTER_ENABLED` (`false`), `HF_TOKEN` (opt Whisper ASR) |
| **Local Workstation Only (Never Cloud)** | `OLLAMA_ENABLED` (`true` locally; disabled automatically on Vercel), `OLLAMA_BASE_URL` (`http://127.0.0.1:11434`), `OLLAMA_MODEL` (`qwen3:4b-instruct`), `AI_CLOUD_FALLBACK_ENABLED` (`false`), `VOICE_ASR_PROVIDER` (`faster_whisper_local` / `fallback`), `VOICE_TTS_PROVIDER` (`espeak` / `auto`) |

---

## 5. Known Limitations & Rollback Procedure

- **Limitations:** `gemini-3.8-flash` timed out/`503`d and `gemini-3.5-flash` caps at `20 RPD` free tier (`gemini-3.5-flash-lite` is verified stable); local Ollama runs on the developer workstation only (`VERCEL` cloud uses Gemini or deterministic fallback); SQLite `/tmp/ambient.db` on Vercel without `DATABASE_URL` resets per ephemeral worker; neural Indic speech awaits Stage 7.
- **Rollback Procedure:**
  1. **Vercel Staging/Deployment:** Promote or redeploy the previous known-good Vercel Preview/Deployment from the Vercel Dashboard or CLI without touching DNS.
  2. **Git:** Revert the release commit cleanly via `git revert <commit_hash>` and push normally (never rewrite published history).
  3. **Database:** Downgrade Alembic only on staging (`alembic downgrade ca2f4fc6f2f8`) after verifying snapshot backups.
