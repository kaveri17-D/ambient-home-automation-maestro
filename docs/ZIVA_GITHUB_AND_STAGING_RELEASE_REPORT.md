# Ziva — GitHub Release & Vercel Staging Verification Report

**Release Date:** 2026-12-11  
**Repository:** `kaveri17-D/ambient-home-automation-maestro` (`https://github.com/kaveri17-D/ambient-home-automation-maestro`, visibility: `PUBLIC`)  
**Branch:** `main`  
**Release Commits Pushed:**
- `96e8a03a5b6cf41f2735040d8603cb347856c150` — `feat(ziva): complete Gemini cloud AI and local Qwen3 milestones` (`57 files changed, 9168 insertions(+), 427 deletions(-)`)
- `35e6d7cd2cabe4c7d6fdd9866ea2a4752378e1e7` — `fix(security): exclude local .env files from Vercel deployment bundles` (`1 file changed, 8 insertions(+)`)

**Staging / Preview Deployment:**
- **Vercel Project:** `kaveri-d/ambient-home-automation-maestro` (`prj_tFAJJj3zr5jGRKz8QtBEVpI9a9se`)
- **Active Preview Deployment ID:** `dpl_5RZDeZ7ttGqZhX6uzXR84AaemNyr` (`readyState: READY`, `target: null`)
- **Preview URL:** `https://ambient-home-automation-maestro-lrwvja02o-kaveri-d.vercel.app`
- **Production Status:** **Untouched** (no `vercel --prod` command executed; no DNS or billing changes made)

**Final Release Status:** **`PUSHED_AND_STAGING_VERIFIED`** *(with documented Preview caveats: Preview env vars `GEMINI_API_KEY`, `DATABASE_URL`, `JWT_SECRET_KEY`, and `ENVIRONMENT=staging` are not yet set in Vercel Project Settings, and Vercel Deployment Protection blocks unauthenticated browser visitors)*

---

## 1. Repository & Secret Hygiene Audit

- **Tracked Environment Files (`git ls-files '*env*'`):** `.env.example`, `.env.local.example`, `backend/.env.example`, `backend/alembic/env.py`, and `frontend/.env.example` only.
- **Ignored Local Files (`git check-ignore`):** `.env.local`, `backend/.env`, `frontend/.env.local` are ignored by Git.
- **Git History & Workspace Secret Scan:** Pattern checks (`AIza...`, `AQ....`, `sk-or-v1-...`, `hf_...`) returned only synthetic test fixtures (`hf_secret1234567890abcdef`, `AIzaFakeKeyDoNotLeak123456` in `backend/tests/test_ziva_ai_brain.py`) and zero live credentials.
- **Critical Staging Bundle Security Catch & Fix:**
  - During the initial Preview deployment (`dpl_2HR2pi497oizio2KNQvGtXmEzyU8`), `/health` reported `ai_gemini: configured` and `/api/v1/ai/providers/status` showed Gemini active even though `vercel env ls preview` reported zero Preview env vars.
  - Root cause: root `.vercelignore` omitted `.env` and `**/.env*`, allowing `vercel deploy` to upload local `.env` / `backend/.env` into the Preview bundle.
  - Remediation: deleted `dpl_2HR2pi497oizio2KNQvGtXmEzyU8` (`vercel rm`), updated `.vercelignore` to exclude `.env`, `.env.*`, `**/.env`, and `**/.env.*` (while preserving `!.env.example` / `!.env.local.example`), committed and pushed `35e6d7c` to `origin/main`, and deployed clean Preview `dpl_5RZDeZ7ttGqZhX6uzXR84AaemNyr`.
  - Clean Preview `/health` immediately confirmed `ai_gemini: "fallback_deterministic"` and `/api/v1/ai/providers/status` confirmed `"gemini": {"configured": false, "available": false}` — proving zero local `.env` credentials were bundled.
- **Credential Rotation Advisory:** A Gemini API key previously shared in user chat history was **never** copied or committed; manually revoke/rotate it in Google AI Studio (`https://aistudio.google.com/app/apikey`), update local `backend/.env`, and configure `GEMINI_API_KEY` securely inside Vercel Project Settings -> Environment Variables (Preview / Production).

---

## 2. Pre-Release Validation Results (Re-Run on 2026-12-11)

| Check | Command / Scope | Outcome | Notes |
| --- | --- | --- | --- |
| Backend Lint | `.venv/bin/ruff check .` | **Passed** | `All checks passed!` |
| Alembic Migration | `DATABASE_URL=sqlite:////tmp/ziva_release_alembic.db .venv/bin/alembic upgrade head` | **Passed** | `63cd4eb2415d -> d4a8e219c0f1 (head)` |
| App Startup & `/health` | FastAPI lifespan + `/health` check | **Passed** | HTTP `200`; `database: connected`, `redis: fallback_memory`, `mqtt: disconnected`, `simulator: stopped`, `ai_gemini: configured` |
| Local Ollama Daemon | `http://127.0.0.1:11434/api/tags` | **Verified** | `['qwen3:4b-instruct', 'qwen3:4b']` |
| Live AI Smoke Tests | `RUN_LIVE_AI_SMOKE=1 OLLAMA_ENABLED=true pytest tests/test_ziva_ai_live_smoke.py -v` | **2 passed, 1 skipped** | `test_live_gemini_smoke` PASSED, `test_live_ollama_smoke` PASSED, `test_live_openrouter_smoke` SKIPPED (`OPENROUTER_ENABLED=false`) |
| Full Backend Test Suite | `.venv/bin/pytest -v` | **46 passed, 3 skipped** | `27.18 s`; unit, Stage 5 AI brain, Stage 6 Ollama & confirmation security, WebSockets, ownership isolation, offline ASR; 3 skipped opt-in live smoke tests |
| Frontend ESLint | `npm run lint` | **Passed** | `✔ No ESLint warnings or errors` |
| Frontend TypeScript & Build | `npx tsc --noEmit && npm run build` | **Passed** | `14/14` static pages compiled cleanly |

---

## 3. Vercel Staging (`Preview`) Audit & Live Verification

### 3.1 Configuration & Environment Variable Checklist

`vercel env ls --non-interactive` confirmed `Production` has `HF_TOKEN`, `JWT_SECRET_KEY`, and `NEXT_PUBLIC_APP_NAME`, while **`Preview` currently has no environment variables configured**.

| Env Var Name | Scope | Required for Staging? | Current Preview State |
| --- | --- | --- | --- |
| `ENVIRONMENT` | Backend | **Mandatory** (`staging`) | Unset (defaults to `development`) |
| `JWT_SECRET_KEY` | Backend | **Mandatory** (`>= 32` chars when `ENVIRONMENT=staging`) | Unset (fallback dev key used under `development`) |
| `DATABASE_URL` | Backend | **Mandatory for persistence** (PostgreSQL + asyncpg/psycopg) | Unset (uses ephemeral `/tmp/ambient.db`) |
| `GEMINI_API_KEY` | Backend | **Mandatory for Cloud LLM** | Unset (honestly uses `deterministic_multilingual`) |
| `GEMINI_ENABLED` / `GEMINI_MODEL` / `AI_PRIMARY_PROVIDER` / `AI_ALLOW_PAID_MODELS` | Backend | Recommended (`true` / `gemini-3.5-flash-lite` / `gemini` / `false`) | Code defaults active |
| `HF_TOKEN` | Backend | Optional (Whisper ASR on Vercel) | Set on Production only; unset on Preview |
| `NEXT_PUBLIC_API_URL` / `NEXT_PUBLIC_WS_URL` | Frontend | Optional (leave unset for same-origin `/api/v1` + `wss://<host>/ws`) | Unset (uses same-origin correctly) |
| `OLLAMA_ENABLED` | Local Only | **Forbidden in cloud** (`config.py` auto-disables on `VERCEL`) | Auto-disabled (`available: false`) |

### 3.2 Authenticated Preview HTTP / API Verification (`vercel curl`)

Because Vercel Deployment Protection is active on team preview URLs, API endpoints on `https://ambient-home-automation-maestro-lrwvja02o-kaveri-d.vercel.app` were verified via `vercel curl` using the authenticated Vercel owner session:

1. `GET /health` -> **`HTTP/2 200`**: `{"status":"ok","environment":"development","services":{"database":"connected","redis":"fallback_memory","mqtt":"disconnected","simulator":"stopped","ai_gemini":"fallback_deterministic","ai_primary_provider":"gemini","ziva_voice":"hybrid","ziva_asr":"fallback"},"websocket_clients":0,"voice_websocket_clients":0}`.
2. `GET /login` & `GET /ai` -> **`HTTP/2 200`** (Next.js dark-mode HTML served).
3. `GET /api/v1/rooms` (unauthenticated) -> **`HTTP/2 401`** (`{"detail":"Authentication credentials were not provided."}`).
4. `POST /api/v1/auth/register` (`User A`) -> **`HTTP/2 201`**; `GET /api/v1/auth/me` -> **`HTTP/2 200`** (`id: 2`).
5. `GET /api/v1/ai/providers/status` -> **`HTTP/2 200`**: `gemini.configured: false`, `openrouter.configured: false`, `ollama.available: false`, `deterministic.available: true`, `allow_paid_models: false`, zero exposed secrets.
6. `POST /api/v1/rooms` (`Living Room`) -> **`HTTP/2 201`** (`id: 5`); `POST /api/v1/devices` (`Living Room Light` `id: 9`, `Front Door Lock` `id: 10`) -> **`HTTP/2 201`**.
7. `POST /api/v1/devices/9/control` (`{"is_on": true, "state_payload": {"brightness": 50}}`) -> **`HTTP/2 200`** (`is_on: true`, `brightness: 50`, `power_watts: 7.0`).
8. `POST /api/v1/ai/chat` (`"Hello Ziva, what can you do?"`) -> **`HTTP/2 200`** (`provider_used: deterministic_multilingual`, `used_remote_llm: false`, `latency_ms: 151`).
9. `POST /api/v1/ai/chat` (`"Unlock my front door"`) -> **`HTTP/2 200`** (`provider_used: ziva_tool_router`, `intent: confirmation_required`, `confirmation_required: true`, `"Unlocking Front Door Lock is a sensitive action. Reply 'yes' to confirm."`); `Front Door Lock` remained unchanged (`is_on: false`).
10. Cross-user isolation (`User B` registered -> **`HTTP/2 201`**): `GET /api/v1/devices` returned `[]`; `POST /api/v1/devices/9/control` returned **`HTTP/2 404`** (`{"detail":"Device not found."}`).

### 3.3 Built-In Browser Preview Verification

- **Agent:** `Staging Deployment Browser Verifier` (`a0c7c56b-1daa-46e7-8001-ddafc948cfc9`), verified against host `BROWSER_HOST_FACTS`.
- **Visited Origins:** `https://ambient-home-automation-maestro-lrwvja02o-kaveri-d.vercel.app`, `https://vercel.com` (`blocked_origins: https://vercel.com`).
- **Result:** **`BLOCKED_VERCEL_DEPLOYMENT_PROTECTION`** — unauthenticated browser navigation to `/login` redirected via `vercel.com/sso-api` to `Log in to Vercel` (`https://vercel.com/login`). Per security policy, no Vercel sign-in or Deployment Protection bypass was attempted.
- **Evidence:** `browser_evidence/a0c7c56b-1daa-46e7-8001-ddafc948cfc9/final_step_4.png`.

---

## 4. Known Limitations & Remaining User Actions

1. **Preview Environment Variables Not Configured:** Configure rotated `GEMINI_API_KEY`, persistent PostgreSQL `DATABASE_URL` (with `alembic upgrade head` applied), `JWT_SECRET_KEY` (`>= 32` chars), and `ENVIRONMENT=staging` in Vercel Project Settings (`Preview` scope) so staging runs with persistent storage and live cloud Gemini instead of `/tmp/ambient.db` and deterministic fallback.
2. **Vercel Deployment Protection on Previews:** Unauthenticated browser users see the Vercel SSO screen on Preview URLs; sign into Vercel as team `kaveri-d` in your browser to interactively inspect the Preview UI, or share a team-scoped Preview link.
3. **Production Untouched:** Existing Production deployment (`https://ambient-home-automation-maestro.vercel.app`) was intentionally not modified.
4. **Workstation-Only Components:** Local Ollama (`qwen3:4b-instruct`), local Faster Whisper, eSpeak TTS, and physical ESP32/MQTT hardware remain local/Stage 7 scope and do not run inside Vercel Serverless Functions.

---

## 5. Rollback Summary

- **GitHub:** `git revert 35e6d7c 96e8a03 && git push origin main` (never force-push or rewrite history).
- **Vercel:** `vercel rm https://ambient-home-automation-maestro-lrwvja02o-kaveri-d.vercel.app --yes` removes the Preview deployment without affecting Production.
- **Database:** Against staging PostgreSQL only after backup: `alembic downgrade ca2f4fc6f2f8`.
