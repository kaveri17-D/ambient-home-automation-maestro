# WebSocket Reliability Report

## 1. Implementation ([main.py](file:///home/system/Desktop/AMBIENT/backend/app/main.py) & [ziva-speech-panel.tsx](file:///home/system/Desktop/AMBIENT/frontend/src/components/voice-assistant/ziva-speech-panel.tsx))
- **Auth & Isolation:** Subprotocol bearer JWT auth (`ziva.bearer`), `jti` revocation check on connect, per-user connection isolation (`voice_ws_manager`).
- **Lifecycle & Resilience:** Explicit `wsState` (`connecting` / `ready` / `reconnecting` / `fallback_http`), `waitForWsReady(1500ms)`, `25s` `ping`/`pong` keepalive, exponential backoff reconnect, `visibilitychange`/`online` auto-recovery, and automatic observable HTTP fallback on mid-turn disconnect.
- **Abuse & Replay Protection:** `131072`-byte text frame limit, `25 msgs / 10s` per-connection rate limit, and `client_turn_id` 120s per-user idempotency cache.

## 2. Verification
- `test_ws_voice_idempotency_ping_and_frame_limits` **PASSED**.
- `test_ws_voice_rejects_invalid_and_revoked_tokens_and_handles_concurrent_users` **PASSED**.
- Live Preview `/ai`: Immediate submission after load succeeded cleanly on first attempt without `"Voice WebSocket disconnected mid-turn"` error.
