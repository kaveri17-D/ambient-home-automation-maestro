# Ziva Stage 5.1 — Live Provider Compatibility, Configuration & Validation Report

**Date:** 2026-12-02  
**Repository:** `kaveri17-D/ambient-home-automation-maestro`  
**Deployment Target:** `https://ambient-home-automation-maestro.vercel.app` (not modified/redeployed in Stage 5.1)

---

## 1. Executive Validation Verdict

- **Primary Model Verification (`ai.google.dev`):** Official Google AI Studio documentation confirms **`gemini-3.8-flash`** is an active Gemini 3 Flash model supporting the **Free Tier**, 1M input token context, and native structured **function calling** (replacing deprecated `gemini-3.7-flash`). Meanwhile `gemini-2.0-flash` was shut down (June 1, 2026) and `gemini-2.5-flash` was deprecated (routing to `gemini-3.5-flash-lite`). `ALLOWED_FREE_GEMINI_MODELS` in `backend/app/ai/providers/gemini.py` was updated accordingly (`gemini-3.8-flash`, `gemini-3.5-flash`, `gemini-3.5-flash-lite`, `gemini-2.5-flash`, `gemini-2.5-flash-lite`).
- **Live Hosted API Execution Status:** **`BLOCKED_MISSING_CREDENTIALS`**
  - Neither `GEMINI_API_KEY` nor `OPENROUTER_API_KEY` is currently configured in local environment variables, `backend/.env`, or Vercel Production (`vercel env ls production` shows `HF_TOKEN`, `JWT_SECRET_KEY`, and `NEXT_PUBLIC_APP_NAME` only). Local Ollama (`http://localhost:11434`) is also not running (`OLLAMA_NOT_RUNNING`).
  - **Honesty Guarantee:** No live external Gemini/OpenRouter request could be executed during this run; therefore live API authentication, live Gemini responses, and live multi-turn latency against Google AI Studio remain **pending until `GEMINI_API_KEY` is provided**. Running `backend/scripts/validate_ziva_live.py --json` exited cleanly with code `2` and status `BLOCKED_MISSING_CREDENTIALS` without faking success.

---

## 2. Primary Provider & Configuration Summary

- **Exact Configured Model IDs & Chain (`backend/app/core/config.py`, `backend/app/ai/provider_factory.py`):**
  - Primary provider: `AI_PRIMARY_PROVIDER=gemini` using `GEMINI_MODEL=gemini-3.8-flash` (`GEMINI_ENABLED=true`, activated only when `GEMINI_API_KEY` is non-empty).
  - Secondary fallback: `AI_FALLBACK_PROVIDER=openrouter` (`OPENROUTER_ENABLED=false` by default; strictly requires `:free` suffix such as `meta-llama/llama-3.3-70b-instruct:free` and valid `OPENROUTER_API_KEY`).
  - Local fallback: `AI_LOCAL_PROVIDER=ollama` (`OLLAMA_ENABLED=false`, `OLLAMA_MODEL=qwen3:4b`, `http://localhost:11434`, auto-disabled when `VERCEL=1`).
  - Final resilience fallback: `DeterministicProvider` (`route_smart_home_tools` + `DeterministicMultilingualLLMAdapter`), explicitly reporting `used_remote_llm=False`.
- **Verification Helpers Added in Stage 5.1:**
  - `GeminiProvider.verify_model_availability()` (`backend/app/ai/providers/gemini.py`) queries `GET https://generativelanguage.googleapis.com/v1beta/models/{model}` using header `x-goog-api-key` to verify auth, availability, `generateContent` support, and token limits before issuing prompts.
  - `usage_tracker.mark_error()` (`backend/app/ai/usage_tracker.py`) applies `redact_sensitive_text()` to stored error strings cleanly.

---

## 3. Live Validation Script & Verification Results

- **Script Created:** `backend/scripts/validate_ziva_live.py` (opt-in, **zero HTTP mocking**, backed by real SQLite DB + `seed_database` + `IoTSimulator.set_sensor_override`).
- **Executed Command & Observed Output:**
  ```bash
  cd backend && PYTHONPATH=. .venv/bin/python scripts/validate_ziva_live.py --json
  ```
  - Exit Code: `2`
  - Observed JSON Status:
    ```json
    {
      "primary_configured_provider": "gemini",
      "configured_gemini_model": "gemini-3.8-flash",
      "gemini_enabled_and_keyed": false,
      "openrouter_enabled_and_keyed": false,
      "allow_paid_models": false,
      "model_availability": null,
      "status": "BLOCKED_MISSING_CREDENTIALS",
      "results": [],
      "failures": [
        "No live hosted free-tier LLM credentials configured (set GEMINI_API_KEY, or OPENROUTER_ENABLED=true + OPENROUTER_API_KEY)."
      ]
    }
    ```
- **Mocked Unit + Integration Verification (`backend/tests/`):**
  - `.venv/bin/ruff check .`: `All checks passed!`
  - `PYTHONPATH=. .venv/bin/pytest -v`: **`37 passed, 3 skipped in 28.36s`** (including mocked `verify_model_availability()`, `gemini-3.8-flash` function calling, `:free` OpenRouter fallback, paid-model blocking, ownership guards, and real `IoTSimulator` sensor/device mutations; the 3 opt-in live smoke tests in `test_ziva_ai_live_smoke.py` skipped cleanly because `RUN_LIVE_AI_SMOKE=1` + API keys are unset).

### Prompt Verification Matrix (`validate_ziva_live.py`)

| # | Prompt | Live Status | Automated Suite Coverage (`test_ziva_ai_brain.py`) | Expected Live Verification Condition |
| --- | --- | --- | --- | --- |
| 1 | `"Hey Ziva, how are you?"` | Pending `GEMINI_API_KEY` | Mocked Gemini REST verified | `used_remote_llm=True`, natural EN reply |
| 2 | `"Aaj Nagpur mein weather kaisa hai?"` | Pending `GEMINI_API_KEY` | Hinglish + Open-Meteo verified (mocked HTTP) | Hinglish natural weather reply |
| 3 | `"Marathi madhe bol na."` | Pending `GEMINI_API_KEY` | Sticky `mr-IN` session verified (mocked HTTP) | `response_language="mr-IN"`, natural Marathi |
| 4 | `"Explain artificial intelligence in simple words."` | Pending `GEMINI_API_KEY` | Language persistence across turns verified | Continues replying in `mr-IN` |
| 5 | `"Turn on the living room light."` | Pending `GEMINI_API_KEY` | Structured `functionCall` + DB verified | Non-empty `tool_calls` + DB `is_on=True` |
| 6 | `"Set the living room brightness to 50 percent."` | Pending `GEMINI_API_KEY` | `set_brightness` + DB verified | `tool_calls` + DB `brightness=50` |
| 7 | `"Turn off the living room lights and tell me the temperature."` | Pending `GEMINI_API_KEY` | 3-tool batch + simulator `31.5°C` verified | DB `is_on=False` + sensor reading tool call |
| 8 | `"Actually, set them to 30 percent instead."` | Pending `GEMINI_API_KEY` | Pronoun/room coreference verified | DB `is_on=True`, `brightness=30` |

---

## 4. Free-Tier Safeguards & Restrictions

1. **No Paid Model Fallback:** `AI_ALLOW_PAID_MODELS=false` blocks non-allowlisted Gemini models (`pro`/`ultra`/unapproved IDs) and any OpenRouter model lacking `:free`, raising `PaidModelBlockedError`.
2. **No Automatic Credit Purchases:** OpenRouter HTTP `402 Payment Required` raises `PaidModelBlockedError` immediately and triggers fallback without purchasing credits.
3. **Bounded Retries & Request Timeouts:** `AI_REQUEST_TIMEOUT_SECONDS=25` bounds every HTTP call; `GeminiProvider` retries transient `5xx`/network errors at most `2` times (`min(2.0, 0.35 * 2^attempt)`) and never retries HTTP `401`/`403`/`429`.
4. **Rate-Limit & Budget Protection:** HTTP `429` activates a 300-second cooldown in `AIUsageTracker`; `AI_DAILY_REQUEST_LIMIT=40` stops remote LLM calls once reached and falls back to `DeterministicProvider`.
5. **Secret Redaction & Usage Visibility:** Gemini auth uses `x-goog-api-key` headers (never URL query strings); `redact_sensitive_text()` scrubs bearer/API/JWT tokens across context turns and `usage_tracker` error logs; `GET /api/v1/ai/providers/status` reports request/token/error telemetry cleanly without exposing keys.
6. **Provider Privacy & Quota Trade-offs:** Google AI Studio free tier applies lower RPM/RPD limits and may use free-tier prompts for product improvement per Google terms (home context avoids sending emails, hardware IDs, MQTT topics, or credentials).

---

## 5. Production Readiness Audit (`vercel.json`, Backend & DB)

No deployment files (`vercel.json`) were modified in Stage 5.1; `vercel.json` is already aligned (`fluid: true`, `maxDuration: 300`, `/api/v1/*` and `/ws/*` routed to `backend/index.py`).

| Area | Current State | Readiness & Action Needed Before Live Traffic |
| --- | --- | --- |
| **Vercel Serverless Compatibility** | `backend/index.py` sets `VERCEL=1`; `OllamaProvider` auto-disables; `backend/requirements.txt` stays lean (<500 MB) without `torch`/`whisper` | Ready; note `AIUsageTracker` is in-process memory (tracked per warm serverless worker) |
| **WebSocket Behaviour (`/ws/voice`)** | Uses `Sec-WebSocket-Protocol: ziva.bearer`; `ziva-speech-panel.tsx` reconnects every 3s and falls back seamlessly to `POST /api/v1/ai/chat` | Ready; HTTP fallback handles short-lived serverless WS disconnects |
| **Persistent Database & Migrations** | Vercel Production currently has **no `DATABASE_URL`**, falling back to ephemeral `/tmp/ambient.db` (`Base.metadata.create_all`) | Attach cloud Postgres (`DATABASE_URL`) in Vercel and run `alembic upgrade head` (`d4a8e219c0f1`) so sessions, device states & reminders persist across instances |
| **API Key Handling** | `GEMINI_API_KEY` & `OPENROUTER_API_KEY` are currently **absent** locally and in Vercel Production; existing `HF_TOKEN` previously returned `401 Unauthorized` on Whisper | Set `GEMINI_API_KEY` (required for live Ziva AI) and refresh `HF_TOKEN` (with *Make calls to Inference Providers*) cleanly without quotes |
| **Timeout Behaviour** | `AI_REQUEST_TIMEOUT_SECONDS=25` × `MAX_TOOL_ROUNDS=4` (< `300s` Vercel Fluid cap), gracefully falling back to deterministic router on timeout | Safe; stays well inside `maxDuration: 300` |

---

## 6. Exact Next Command Once You Add Your Free `GEMINI_API_KEY`

To run real unmocked Stage 5.1 validation locally without saving keys to git:

```bash
cd /home/system/Desktop/AMBIENT/backend
GEMINI_API_KEY="YOUR_FREE_GEMINI_KEY" PYTHONPATH=. .venv/bin/python scripts/validate_ziva_live.py
```

And to execute the opt-in pytest live smoke test:

```bash
cd /home/system/Desktop/AMBIENT/backend
GEMINI_API_KEY="YOUR_FREE_GEMINI_KEY" RUN_LIVE_AI_SMOKE=1 PYTHONPATH=. .venv/bin/pytest tests/test_ziva_ai_live_smoke.py -v
```
