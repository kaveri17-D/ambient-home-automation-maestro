# Final Security and Regression Report

## 1. Security Controls Tested
- **Google OAuth & Auth Security:** PKCE `S256`, HMAC-signed cookies, ID token verification, `email_verified` gate, open-redirect guard, JWT `jti` revocation on `/api/v1/auth/logout` (`14/14` in `test_google_oauth.py`).
- **WebSocket Auth & Replay/Abuse Protection:** Bearer subprotocol auth, invalid/revoked JWT rejection, `131072`-byte frame limit, `25 msgs / 10s` rate limit, `client_turn_id` idempotency (`test_core_reliability_p0_p1.py` & `test_mqtt_and_ws_reliability.py`).
- **Authorization & Multi-User Isolation:** Cross-user device, room, memory, and WebSocket isolation verified across `test_backend.py`, `test_core_reliability_p0_p1.py`, `test_ziva_completion.py`, and `test_mqtt_and_ws_reliability.py`.
- **LLM Tool & Safety Confirmation:** Strict Pydantic schema validation (`ToolCallSpec`), prompt-injection resistance, and lock `confirmed=True` bypass blocked (`test_lock_confirmation_cannot_be_bypassed_by_llm_confirmed_flag`).
- **Dependency Security:** `npm audit` (all deps) → **`0` vulnerabilities**.
