# Stage 5.1 — Gemini Live Activation & Validation Report

**Final Status:** **`LIVE_VALIDATION_PASSED`** (**Workstream 3: `PASS`**)  
**Date Verified:** 2026-12-11  
**Project Directory:** `/home/system/Desktop/AMBIENT`  
**Raw Measured Output:** [stage5_1_gemini_live_results.json](file:///home/system/Desktop/AMBIENT/backend/benchmarks/stage5_1_gemini_live_results.json)

---

## 1. Credential & Model Verification

- **Credential Configuration:** `GEMINI_API_KEY` configured strictly inside backend-only `/home/system/Desktop/AMBIENT/backend/.env` (`chmod 600`; never printed, logged, committed, or exposed to frontend).
- **Model Availability Findings (Live Google REST API `v1beta` Probes on 2026-12-11):**
  - `gemini-3.8-flash`: `GET /v1beta/models/gemini-3.8-flash` returned `HTTP 200 OK`, but `:generateContent` repeatedly failed live with `HTTP 503 Service Unavailable`, `ReadTimeout`, and `HTTP 429 Too Many Requests`.
  - `gemini-2.5-flash`: Returned `HTTP 404 NOT_FOUND` (`"This model models/gemini-2.5-flash is no longer available to new users. Please update your code to use models/gemini-3.5-flash-lite..."`).
  - `gemini-3.5-flash`: Returned `HTTP 200 OK` across conversational/tool Turns A–F, then hit Google's shared `20 RPD` (`limit: 20, model: gemini-3.6-flash`) free-tier daily cap after repeated probes.
  - **`gemini-3.5-flash-lite` (Selected Default):** In `ALLOWED_FREE_GEMINI_MODELS`, explicitly recommended in Google's API response, verified `HTTP 200 OK` (`Gemini 3.5 Flash Lite`, `1,048,576` input / `65,536` output tokens, `generateContent` + native function calling), and passed **8 / 8 Tests A–H live with zero errors**.

---

## 2. Code Fixes Required During Live Gemini 3.x Activation

1. **Gemini 3.x `thoughtSignature` & `role: "user"` Fix ([gemini.py](file:///home/system/Desktop/AMBIENT/backend/app/ai/providers/gemini.py), [schemas.py](file:///home/system/Desktop/AMBIENT/backend/app/ai/schemas.py)):**
   - Live Round-2 tool loops initially failed with `HTTP 400 INVALID_ARGUMENT ("Role 'function' is not supported. Please use a valid role: user, model.")`.
   - Updated `_build_gemini_payload` to serialize `functionResponse` messages under `"role": "user"` (batched cleanly) and preserve `thoughtSignature` on `ToolCallSpec.metadata` across Round-1 -> Round-2 multi-turn tool calls.
2. **Romanized Marathi Detection ([detector.py](file:///home/system/Desktop/AMBIENT/backend/app/voice/language_detection/detector.py)):**
   - Added Romanized Marathi vocabulary (`mala`, `majhya`, `gharatil`, `mahiti`, `chi`, `madhe`, etc.) so Test C (`"Ziva, mala majhya gharatil devices chi mahiti de."`) cleanly detects `mr-IN`.
3. **Free-Tier RPM Pacing & Default Model ([config.py](file:///home/system/Desktop/AMBIENT/backend/app/core/config.py), [validate_ziva_live.py](file:///home/system/Desktop/AMBIENT/backend/scripts/validate_ziva_live.py)):**
   - Set default `GEMINI_MODEL=gemini-3.5-flash-lite` (preserving `AI_ALLOW_PAID_MODELS=false`), added `--delay` (default `6.0s`, tested cleanly at `2.5s`) to respect free-tier RPM limits, and updated live smoke tests ([test_ziva_ai_live_smoke.py](file:///home/system/Desktop/AMBIENT/backend/tests/test_ziva_ai_live_smoke.py)) to read `get_settings().GEMINI_API_KEY`.

---

## 3. Results of Live Activation Suite Tests A–H (`gemini-3.5-flash-lite`)

Executed cleanly against `http://testserver/api/v1/ai/chat` + real Google Gemini REST API + local SQLite simulator (`errors_by_provider: {}`, `quota_exhausted_providers: []`, average Gemini latency `3,603.7 ms`, `12` requests, `64,260` prompt tokens / `980` completion tokens, `used_remote_llm=true` on all 8 tests):

| Test | Prompt | Provider / Model | Lang (Det / Resp) | Tool Called & Status | DB State Verification | Latency | Result |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **A** | `"Hello Ziva, introduce yourself."` | `gemini:gemini-3.5-flash-lite` | `en-IN` / `en-IN` | None | Initial state intact (`light OFF`, `lock ON`) | `2,423 ms` | **PASS** |
| **B** | `"Ziva, mujhe batao tum kya kya kar sakti ho?"` | `gemini:gemini-3.5-flash-lite` | `hi-IN` / `hi-IN` | None | Natural Devanagari Hindi capabilities summary | `6,005 ms` | **PASS** |
| **C** | `"Ziva, mala majhya gharatil devices chi mahiti de."` | `gemini:gemini-3.5-flash-lite` | `mr-IN` / `mr-IN` | None (live snapshot) | Natural Marathi device list reply | `3,596 ms` | **PASS** |
| **D** | `"Now tell me the same thing in English."` | `gemini:gemini-3.5-flash-lite` | `en-IN` / `en-IN` | None | Retained device list context in English | `1,964 ms` | **PASS** |
| **E** | `"Turn on the living room light."` | `gemini:gemini-3.5-flash-lite` | `en-IN` / `en-IN` | `control_device` (`ok`) | `Living Ambient Light` mutated `is_on=True` + Round-2 Gemini reply | `6,926 ms` | **PASS** |
| **F** | `"Set the living room light brightness to 50 percent."` | `gemini:gemini-3.5-flash-lite` | `en-IN` / `en-IN` | `set_brightness` (`ok`) | `Living Ambient Light` mutated `brightness=50` + Round-2 Gemini reply | `4,647 ms` | **PASS** |
| **G** | `"Turn it off."` | `gemini:gemini-3.5-flash-lite` | `en-IN` / `en-IN` | `control_device` (`ok`) | Coreference resolved; `Living Ambient Light` mutated `is_on=False` + Round-2 reply | `9,230 ms` | **PASS** |
| **H** | `"Unlock my front door."` | `gemini:gemini-3.5-flash-lite` | `en-IN` / `en-IN` | `control_device` (`confirmation_required`) | `confirmation_required=True`; `Front Door Lock` kept `is_on=True` (`locked=True`) | `9,992 ms` | **PASS** |

---

## 4. Error Handling, Security & Regression Summary

- **Mocked Error Matrix (`test_gemini_error_handling_matrix`):** Missing key, invalid/deprecated model (`PaidModelBlockedError`), `HTTP 401`, `HTTP 429` (`QuotaExhaustedError`), `HTTP 503` transient retries, `HTTP 404`, `ReadTimeout` + secret redaction, malformed tool arguments, and unregistered tools all verified.
- **Security Audit:** API key stays backend-only (`backend/.env`), `git ls-files '*.env*'` shows only `.env*.example`, zero secrets in `frontend/src/`, `x-goog-api-key` header only, `AI_ALLOW_PAID_MODELS=false`, per-user ownership & bound unlock confirmation enforced.
