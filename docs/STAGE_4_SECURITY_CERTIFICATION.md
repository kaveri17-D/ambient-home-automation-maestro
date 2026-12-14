# Stage 4 — Security Certification Report

**Verdict:** **CERTIFIED (Software Controls; Google OAuth & Physical Hardware Externally Blocked)**

## 1. Controls Implemented & Verified
- **Security Headers (`backend/app/main.py`):** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and `Cache-Control: no-store` on `/api/v1/auth/*` (`test_security_headers_jwt_revocation_and_auth_rate_limit`: **Passed**).
- **JWT Revocation (`backend/app/core/security.py`, `google_auth.py`):** `jti` claim added to all issued JWTs; `/api/v1/auth/logout` revokes `jti` immediately; `decode_access_token()` rejects revoked tokens across **both** REST endpoints and WebSockets (`/ws/live`, `/ws/voice`) (**Passed**).
- **Brute-Force Rate Limiting (`backend/app/api/v1/auth.py`):** Failed logins rate-limited per IP+email (`10` failures/60s -> HTTP `429`), registration rate-limited per IP, structured `ziva.security` logs emitted (**Passed**).
- **Authorization & Safety Gates:** Household role enforcement (`owner`/`admin`/`member`/`guest`), single-use TTL-bound lock/alarm confirmation (`_handle_pending_confirmation`), Fernet-encrypted hardware credentials (`secrets.py`), LAN SSRF guard (`is_authorized_local_host`), and prompt-injection scrubbing (`sanitize_untrusted_context`) (**Passed**).
- **Frontend Dependency Audit (`npm audit --omit=dev`):** `0` critical, `2` high, `1` moderate (documented transitive findings in Next 15 ecosystem; no critical exposure).
- **Blocked:** Live Google OAuth (`GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` not provisioned).
