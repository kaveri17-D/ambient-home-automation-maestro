# Ziva — Complete Staging Readiness Audit Report

**Audit Date:** 2026-12-11  
**Baseline Audited:** `c3a0363fab56cc18a9b4115980cfbb3478008ddf`  
**Scope:** Full-stack audit of all 34 files in `frontend/src/` and all modules under `backend/app/`, `backend/alembic/`, and `vercel.json`.

---

## 1. Executive Summary

A deep line-by-line audit identified **1 P0 frontend bug**, **10 P1 security/reliability bugs**, and **15+ P2/P3 integration, UX, responsive, and accessibility gaps**. All P0 and P1 bugs and major P2 feature/responsiveness gaps were fixed without altering existing architecture, database schemas, or Production environment variables.

---

## 2. Issues Discovered & Fixed (Prioritized)

### P0 — Critical Security / Data / Core Blocker
1. **"New Session" in Ziva AI bricked chat with HTTP `404` when `/ws/voice` was offline (`ziva-speech-panel.tsx`)**
   - **Root Cause:** `handleNewSession()` generated an unpersisted client UUID and sent it to `/api/v1/ai/chat`, which strictly rejects unknown `session_id` values in `load_owned_session()` (`404 Session not found`). Because `turns` became `[]`, the "New Session" button disappeared, stranding the user.
   - **Fix Applied:** `handleNewSession()` now resets `sessionUuid` to `null` (clearing `sessionStorage` and in-flight state), allowing backend `process_voice_chat_turn` to mint an owned DB session on the next message, and persists valid `sessionUuid` + loads turn history cleanly via `GET /api/v1/voice/sessions/{uuid}/turns`.

### P1 — High-Severity Security, Backend & Core UI Bugs
1. **Sensitive device confirmation bypass in Deterministic fallback & LangGraph `/api/v1/ai/command` (`router.py`, `maestro_graph.py`)**
   - **Root Cause:** Deterministic category batch (`turn off all cameras/locks`), room-scoped batch, and single-device control only guarded `lock` in single-device mode; `maestro_graph.py` `safety_node` only blocked disabling `alarm` during `critical` alerts.
   - **Fix Applied:** Enforced `confirmation_required` + `PendingConfirmation` for all `{"lock", "alarm", "camera"}` turn-off/unlock/disarm actions in `router.py`, and blocked unconfirmed sensitive disables + non-dict actions + offline mutations in `maestro_graph.py`.
2. **Gemini REST schema HTTP `400` on 0-arg tools & silent blank-response masking (`gemini.py`, `openrouter.py`)**
   - **Root Cause:** Empty `OBJECT` schemas included `"properties": {}` (rejected by Gemini `v1beta`), and empty `candidates`/`choices` returned an empty reply without triggering provider failover.
   - **Fix Applied:** Stripped empty `"properties"` in `_to_gemini_schema()` and raised `ProviderUnavailableError(..., retryable=True)` on empty responses with zero tool calls.
3. **Automation Engine crashes on SQLite naive datetimes, `None` `time_range`, string `"false"`, & non-numeric thresholds (`automation_engine.py`, `device_service.py`)**
   - **Root Cause:** Naive SQLite `manual_override_until > now` raised `TypeError`; `cond.get("start_hour", 0)` returned `None` -> `int(None)` crashed; `"false"` evaluated truthy via `bool("false")`; offline devices were mutated; voice-assistant manual overrides were ignored.
   - **Fix Applied:** Normalized `tzinfo`, handled `None`/invalid values cleanly, fixed boolean string parsing and `neq` operator, guarded offline devices, and honored `manual_override_minutes` for `source="voice_assistant"`.
4. **Hardcoded dev JWT secret warning & bcrypt 72-byte password `500` crash (`config.py`, `schemas/domain.py`, `security.py`)**
   - **Fix Applied:** Added `"dev-only-ambient-maestro-secret-key-change-in-prod"` to `INSECURE_JWT_PLACEHOLDERS` and validated UTF-8 password byte length `<= 72` (`HTTP 422` instead of `500`).
5. **Voice `pcm16` `ZeroDivisionError` & unbounded file upload RAM spike (`processor.py`, `voice.py`, `tts_adapter.py`, `asr_adapter.py`, `main.py`)**
   - **Fix Applied:** Validated `channels in {1, 2}` and `8000 <= sample_rate <= 96000`; capped `file.read(VOICE_MAX_AUDIO_BYTES + 1)`; wrapped raw `pcm16` in WAV for Hugging Face ASR; added `"--"` + `15s` timeout to `espeak-ng`; guarded `/ws/voice` non-dict JSON and premature `active_session_uuid` overwrites.
6. **Ziva AI composer freeze on WebSocket drop & `401` session expiry failure (`ziva-speech-panel.tsx`, `api.ts`, `ambient-provider.tsx`, `app-shell.tsx`)**
   - **Fix Applied:** Cleared `sending` state with retryable alert on mid-turn WS close; dispatched `"ambient:unauthorized"` event on `401` to trigger immediate token clearing, WS closure, and `/login` redirect; suppressed protected route mounting while unauthenticated.
7. **Stale `?? 1` IDs & unhandled Promise rejections across forms and controls (`devices`, `automations`, `simulator`, `rooms`, `sensors`, `activity`, `indoor-climate-gauge.tsx`, `security-and-lights-panel.tsx`)**
   - **Fix Applied:** Synced form defaults dynamically with loaded IDs, added empty-dependency guards, added `try/catch` error feedback on every mutation, fixed `SimulatorPage` blank-input `"" -> 0` override bug, and prevented `QuickLockPill` 1-click accidental unlock via a 2-step confirmation tap.

### P2 / P3 — Functional Parity, UX, Responsiveness & Accessibility Improvements
1. **Productivity REST API & Dedicated `/productivity` UI (`backend/app/api/v1/productivity.py`, `frontend/src/app/productivity/page.tsx`):** Exposed full user-scoped CRUD for `ZivaReminder`, `ZivaAlarm`, `ZivaTimer`, and `ZivaTask` so items created via Ziva AI or manually in `/productivity` persist and sync in Neon.
2. **Device, Sensor, Simulator & Settings Parity:** Added debounced `DeviceCard` sliders (`light`, `curtain`), fan speed & AC temperature/mode controls, device & sensor deletion with confirmation, sensor creation UI, simulator `DELETE /api/v1/simulator/sensor-override` clear button, Settings Ziva language/mode preferences UI, and dynamic Ziva clarification candidate buttons.
3. **Responsive & Accessibility Fixes:** Fixed `390px` horizontal wraps (`flex-wrap`, `grid-cols-2 sm:grid-cols-3`), `768px` tablet 2-column dashboard (`md:grid-cols-12`), sticky desktop sidebar, scrollable `role="dialog"` mobile drawer with Escape close, `<label htmlFor>` / `aria-label` attributes, keyboard-accessible sensor cards, and unique `useId()` SVG gradient IDs in `ZivaOrb`.

---

## 3. Verification Summary After Fixes

- **Backend Ruff:** `All checks passed!`
- **Backend Pytest:** `48 passed, 3 skipped` (`3 skipped` are opt-in live AI smoke tests gated on `RUN_LIVE_AI_SMOKE=1`).
- **Frontend ESLint (`npm run lint`):** `No ESLint warnings or errors`.
- **Frontend TypeScript (`npx tsc --noEmit`):** Passed cleanly.
- **Frontend Production Build (`npm run build`):** `15/15` static routes compiled cleanly (including `/productivity`).
