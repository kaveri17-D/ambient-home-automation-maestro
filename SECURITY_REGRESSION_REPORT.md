# Security & Reliability Regression Report

## 1. Security Controls Verified
- **Authentication & Session Revocation:** JWT `jti` revocation on `/api/v1/auth/logout`, password hashing, auth rate limits, and security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Cache-Control: no-store`).
- **Google OAuth Security:** PKCE `S256`, HMAC-signed `HttpOnly`/`SameSite=Lax`/`Secure` cookies, open-redirect guard, `email_verified` check, and single-use handoff (`14/14` passed in [test_google_oauth.py](file:///home/system/Desktop/AMBIENT/backend/tests/test_google_oauth.py)).
- **WebSocket & Memory Isolation:** `/ws/voice` bearer subprotocol auth, `131072`-byte frame limit, `25 msgs / 10s` rate limit, `client_turn_id` 120s idempotency cache, and strict per-user device/memory isolation (`5/5` passed in [test_core_reliability_p0_p1.py](file:///home/system/Desktop/AMBIENT/backend/tests/test_core_reliability_p0_p1.py)).
- **Lock Confirmation Anti-Bypass:** Verified `execute_tool_call` with `confirmed=True` and `backend_verified_confirmation=False` still returns `confirmation_required` and leaves lock unchanged.
- **Dependency Security:** `npm audit` (including `devDependencies`) reports **`0` vulnerabilities**.
