# Ziva AI Brain — Stage 5 Verification & Test Report

**Date:** 2026-12-02  
**Suite:** Backend (`pytest`, `ruff`, `alembic`) + Frontend (`next lint`, `tsc --noEmit`, `next build`)

---

## 1. Test Execution Summary

| Check | Scope | Result | Notes |
| --- | --- | --- | --- |
| `pytest -v` (`backend/tests/`) | 40 total (`test_backend.py`, `test_voice_stage1.py`, `test_voice_stage3.py`, `test_voice_stage4.py`, `test_ziva_ai_brain.py`, `test_ziva_ai_live_smoke.py`) | **37 passed, 3 skipped** (`27.53s`) | All external HTTP APIs mocked in `test_ziva_ai_brain.py`; real SQLite DB + simulator mutations verified end-to-end |
| Live Smoke Tests (`test_ziva_ai_live_smoke.py`) | `test_live_gemini_smoke`, `test_live_openrouter_smoke`, `test_live_ollama_smoke` | **3 skipped** | Skipped cleanly because `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `OLLAMA_ENABLED=true`, and `RUN_LIVE_AI_SMOKE=1` are not set in this environment |
| `ruff check .` (`backend/`) | Static lint across Stage 5 + existing backend modules | **Passed (`All checks passed!`)** | 0 errors |
| `alembic upgrade head` | Fresh SQLite schema migration up to `d4a8e219c0f1` | **Passed** | Upgrades cleanly through `d4a8e219c0f1_add_ziva_productivity_tables` |
| `npm run lint` (`frontend/`) | ESLint / Next.js lint | **Passed (`0` errors/warnings)** | Clean |
| `npx tsc --noEmit` (`frontend/`) | Strict TypeScript type-checking | **Passed (`0` errors)** | Clean |
| `npm run build` (`frontend/`) | Next.js 15.5.29 production build | **Passed (`14/14` static pages)** | `/ai` route compiled cleanly (`8.5 kB`) |

---

## 2. Stage 5 Automated Coverage (`backend/tests/test_ziva_ai_brain.py`)

All 20 required automated Stage 5 scenarios are verified against real SQLite database sessions, ownership rules, `IoTSimulator` state, and mocked external provider HTTP transports:

1. **Gemini provider response** (`test_gemini_provider_response`) — Official `:generateContent` REST format, `x-goog-api-key` header, `gemini-3.8-flash`, `usageMetadata` token capture.
2. **Gemini tool calling** (`test_gemini_tool_calling_and_summary`) — Native `functionCall` (`set_brightness`) -> real DB mutation on `Living Ambient Light` -> `functionResponse` -> LLM summary referencing verified result.
3. **OpenRouter provider response** (`test_openrouter_provider_response`) — OpenAI-compatible `:free` request & tool-call parsing.
4. **OpenRouter quota exhaustion & daily budget** (`test_openrouter_quota_exhaustion_and_daily_budget`) — HTTP `429` raises `QuotaExhaustedError`; `AI_DAILY_REQUEST_LIMIT=1` forces safe fallback on subsequent calls without remote spending.
5. **Ollama provider health** (`test_ollama_provider_health`) — Reachable `/api/tags` check (`qwen3:4b`) + explicit `ProviderUnavailableError` when `is_serverless=True`.
6. **Provider fallback** (`test_provider_fallback_gemini_to_openrouter`) — Gemini HTTP `429` fails over automatically to OpenRouter `:free`.
7. **Paid-model blocking** (`test_paid_model_blocking`) — `gemini-2.5-pro` and non-`:free` OpenRouter models raise `PaidModelBlockedError` under `AI_ALLOW_PAID_MODELS=false`.
8. **Multilingual conversation / Hinglish / Marathi session language** (`test_multilingual_hinglish_and_marathi_switching`) — Comfort inference (`"Aaj bahut garmi hai."` without blind device mutation), Hinglish detection (`"Hall ke lights 50 percent kar do"`), and sticky `"Marathi madhe bol na."` language preference (`mr-IN`).
9. **Multi-turn context & pronoun resolution** (`test_multiturn_context_summary_and_pronouns`) — Turn window (`6` turns) triggers rolling `conversation_summary`; `"turn it off"` resolves previous `Living Ambient Light`; `get_conversation_context` retrieves earlier summary.
10. **Multiple tool calls, ambiguity & simulator integration** (`test_multiple_tool_calls_ambiguity_and_simulator`) — Multi-tool round executes `control_room` + `set_fan_speed` + `get_sensor_readings` against simulator-overridden `31.5°C` value in a single turn; `request_clarification` sets `clarification_required=True`.
11. **Ownership, unauthorized tools, confirmations, secret redaction & session isolation** (`test_ownership_unauthorized_tools_confirmations_and_isolation`) — Blocks cross-user `session_id` (HTTP `404`), blocks cross-user `device_id`, rejects unregistered `execute_shell` tool, rejects capability mismatch (`brightness` on `fan`), guards sensitive `lock` unlock (`confirmation_required`), redacts `hf_...` & Bearer JWT strings, and isolates user productivity reminders.
12. **Provider timeout & deterministic fallback honesty** (`test_provider_timeout_and_deterministic_fallback`) — `httpx.ReadTimeout` triggers deterministic fallback (`used_remote_llm=False`, `ziva_tool_router`) and increments `usage_tracker` error counter cleanly.

---

## 3. Existing Regression Suite Verification

- `tests/test_backend.py`: **7/7 passed** (auth, isolation, device control, automation cooldowns, simulator + 8-agent LangGraph `maestro_graph`, WebSockets `/ws/live`).
- `tests/test_voice_stage1.py`: **4/4 passed** (language detection/normalization, VAD, audio validation, ASR, `/ws/voice` isolation).
- `tests/test_voice_stage3.py`: **3/3 passed** (multi-turn EN/HI/MR/Hinglish switching, coreference, TTS, remote LLM adapter fallback, `/ws/voice` isolation).
- `tests/test_voice_stage4.py`: **11/11 passed** (parameter control, batching, scenes, automation rules, sensor/device queries, clarification & confirmations, cross-user isolation, WS session reset, Vercel config).

---

## 4. Live Provider Status & Free-Tier Boundaries

- **Live Credential Status During Verification:** `gemini_configured=False`, `openrouter_configured=False`, `ollama_configured=False`. Therefore live remote provider responses (`Gemini 3.8 Flash`, `OpenRouter :free`, local `Ollama qwen3:4b`) remain **unverified against live endpoints** until API keys are added and `RUN_LIVE_AI_SMOKE=1` is run.
- **Latency Observations (Local Test Suite):** Full 40-item suite including FastAPI startup/seed/teardown per test completed in **27.53s**; individual REST `/api/v1/ai/chat` deterministic turns run locally in single-digit to low double-digit milliseconds (`used_remote_llm=False`), while live cloud LLM round-trips depend on provider RTT and configured `AI_REQUEST_TIMEOUT_SECONDS=25`.
