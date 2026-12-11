# Ziva — Google Authentication Setup & Architecture Guide

This guide documents **Continue with Google** (Google OAuth 2.0 Authorization Code Flow with OpenID Connect, PKCE S256, signed CSRF state binding, and zero-token-in-URL session handoff) for **Ambient Home Automation Maestro (Ziva)**.

---

## 1. Architecture & Security Design

Ziva preserves its single, unified JWT-based authentication and per-user data ownership model (`users` + `get_current_user` + ownership guards across rooms, devices, sensors, automations, productivity items, and voice sessions). Google OAuth never introduces a parallel user table or bypasses existing authorization checks.

### Flow Overview

1. **Status Pre-check (`GET /api/v1/auth/google/status`)**:
   - Returns `{ enabled, client_configured, redirect_uri, scopes }` without leaking secrets.
2. **Authorization Start (`GET /api/v1/auth/google/login`)**:
   - Requires `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. Returns `503` (if `redirect=false`) or redirects cleanly back with `?oauth_error=google_not_configured` (if `redirect=true`).
   - Generates:
     - Cryptographically random `csrf_nonce`
     - OpenID Connect `nonce`
     - RFC 7636 PKCE `code_verifier` and S256 `code_challenge`
   - Signs an `HttpOnly; SameSite=Lax` cookie (`ziva_google_oauth`, Path `/api/v1/auth`, 10-minute TTL) containing `{ csrf, oidc_nonce, code_verifier, redirect_uri, frontend_origin, return_path }`.
   - Validates `frontend_origin` against allowlisted origins (`CORS_ORIGINS`, `FRONTEND_URL`, and request origin) and restricts `return_to` to `/login` or `/register` to prevent open redirects.
   - Redirects the user to `https://accounts.google.com/o/oauth2/v2/auth` requesting scopes `openid email profile`.
3. **Callback Verification (`GET /api/v1/auth/google/callback`)**:
   - Handles user cancellation (`error=access_denied`) cleanly by clearing cookies and redirecting to `<frontend>/<return_to>?oauth_error=access_denied`.
   - Verifies signed `state` query parameter against the `ziva_google_oauth` cookie via constant-time `secrets.compare_digest`.
   - Exchanges the authorization `code` + `code_verifier` server-side at `https://oauth2.googleapis.com/token` (`client_secret` never leaves the backend).
   - Cryptographically verifies the returned `id_token` using `google.oauth2.id_token.verify_oauth2_token(...)` and strictly enforces:
     - `iss` in `{"accounts.google.com", "https://accounts.google.com"}`
     - `aud` matches `GOOGLE_CLIENT_ID`
     - `exp` not expired
     - `nonce` matches the `HttpOnly` cookie's `oidc_nonce`
     - `sub` present and non-empty
     - `email` present and `email_verified is True`
4. **Account Resolution & Safe Linking**:
   - Implemented in `backend/app/services/google_oauth.py` (`resolve_or_link_google_user`):
     1. **Existing Google Identity**: Matches `(provider="google", provider_subject=sub)` -> logs into the linked `User` account without creating duplicates.
     2. **Existing Email/Password User**: If verified `email` matches an existing `User` (case-insensitive) that does not already have a different Google subject linked -> creates a linked `UserOAuthIdentity` record, preserves the existing `user.id`, preserves `hashed_password` (both password login and Google login continue working), and preserves all user data.
     3. **Account Conflict Protection**: If the email belongs to an account already linked to a *different* Google `sub`, login is rejected (`oauth_error=account_conflict`) without overwriting the link.
     4. **New Google Registration**: Creates a new active `User` with `hashed_password=None` and inserts a `UserOAuthIdentity` record. Google-only users cannot authenticate with a password unless they later set one; password checks against `None` safely return `False`.
5. **Zero-Token-in-URL Handoff (`POST /api/v1/auth/google/exchange`)**:
   - Instead of appending `?token=...` in browser URLs, the callback sets a short-lived (`120s`) `HttpOnly; SameSite=Lax` cookie (`ziva_oauth_handoff`) and redirects to `/login?oauth=success` (or `/register?oauth=success`).
   - The frontend calls `POST /api/v1/auth/google/exchange` with `credentials: "include"`, which validates the active user, deletes `ziva_oauth_handoff`, and returns the standard `TokenResponse` (`access_token`, `token_type`, `user`).
6. **Sign Out (`POST /api/v1/auth/logout`)**:
   - Clears Google OAuth temporary cookies (`ziva_google_oauth`, `ziva_oauth_handoff`), while the frontend clears stored bearer state and WebSocket sessions cleanly.

---

## 2. Database Schema & Migration

- **Migration Revision**: `e5f7a318b9c2_add_google_oauth_identities.py` (`down_revision = "d4a8e219c0f1"`).
- **Schema Changes**:
  - `users.hashed_password`: Altered to `nullable=True` (`batch_alter_table` for SQLite compatibility + `ALTER COLUMN DROP NOT NULL` on PostgreSQL).
  - `user_oauth_identities` table:
    - `id`, `user_id` (`FK -> users.id ON DELETE CASCADE`), `provider`, `provider_subject`, `email`, `email_verified`, `avatar_url`, `created_at`, `updated_at`
    - `UniqueConstraint("provider", "provider_subject", name="uq_oauth_provider_subject")`
    - `UniqueConstraint("user_id", "provider", name="uq_oauth_user_provider")`

Google OAuth access/refresh tokens and passwords are **never** stored.

---

## 3. Environment Variables

Configure these **backend-only** environment variables (never expose `GOOGLE_CLIENT_SECRET` or prefix any secret with `NEXT_PUBLIC_`):

| Variable | Scope | Description |
|---|---|---|
| `GOOGLE_CLIENT_ID` | Backend `.env` / Vercel Preview | OAuth 2.0 Web Client ID from Google Cloud Console |
| `GOOGLE_CLIENT_SECRET` | Backend `.env` / Vercel Preview Secret | OAuth 2.0 Web Client Secret from Google Cloud Console |
| `GOOGLE_REDIRECT_URI` | Optional | Explicit callback URL override; when blank, automatically derived from the incoming request origin as `<origin>/api/v1/auth/google/callback` |
| `FRONTEND_URL` | Optional (local dev) | Frontend URL (`http://localhost:3000`) when frontend and backend run on different local ports |

---

## 4. Google Cloud Console Setup Instructions

To activate live Google Sign-In in local development or Vercel Staging/Preview:

1. Open [Google Cloud Console -> APIs & Services -> Credentials](https://console.cloud.google.com/apis/credentials).
2. Configure the **OAuth consent screen** (`External` or internal workspace):
   - App name: `Ziva Smart Home` (Ambient Home Automation Maestro)
   - Scopes: `openid`, `.../auth/userinfo.email`, `.../auth/userinfo.profile`
   - Add your test user Google accounts if the consent screen is in **Testing** mode.
3. Click **Create Credentials -> OAuth client ID -> Web application**.
4. Add **Authorized JavaScript origins**:
   - Local development: `http://localhost:3000`
   - Current staging preview: `https://ambient-home-automation-maestro-cyy6iga5o-kaveri-d.vercel.app`
   - (If using a stable branch or custom staging domain, add that origin too.)
5. Add **Authorized redirect URIs**:
   - Local development:
     `http://localhost:8000/api/v1/auth/google/callback`
   - Current Vercel Preview deployment:
     `https://ambient-home-automation-maestro-cyy6iga5o-kaveri-d.vercel.app/api/v1/auth/google/callback`
   - **Vercel Preview Note:** Because Vercel immutable preview URLs (`*-<hash>-kaveri-d.vercel.app`) change on every new CLI preview deployment, either add each new preview callback URL to Google Cloud Console or bind a stable staging domain/branch URL and set `GOOGLE_REDIRECT_URI` to match.
6. Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in Vercel **Preview** environment settings (or local `backend/.env`), then redeploy Preview:
   ```bash
   vercel env add GOOGLE_CLIENT_ID preview
   vercel env add GOOGLE_CLIENT_SECRET preview
   vercel deploy --yes
   ```

---

## 5. Verification Status (Current Baseline)

- **Code Commit**: `59ae6f7` (`main`)
- **Preview Deployment**: `https://ambient-home-automation-maestro-cyy6iga5o-kaveri-d.vercel.app` (`dpl_8TG28xb3aRwFKfMPDRLyCuxYTbsY`)
- **Database Migration**: Neon PostgreSQL (`solitary-flower-33345536`, `neondb`) migrated cleanly to `e5f7a318b9c2 (head)`; verified `user_oauth_identities` exists and `users.hashed_password` is nullable.
- **Automated Checks**:
  - Backend Ruff: Passed (`0` errors).
  - Backend Pytest: `62 passed, 3 skipped` (the 3 skipped are opt-in live Gemini/OpenRouter/Ollama LLM smoke tests). Includes `14` passing test runs in `backend/tests/test_google_oauth.py` using mocked Google token HTTP responses and mocked `verify_oauth2_token` verification.
  - Frontend ESLint, `npx tsc --noEmit`, and `next build`: Passed (`15/15` static routes).
- **Live Staging Verification**:
  - `/health`: `200 OK`, PostgreSQL connected, Gemini configured (`staging`).
  - `/api/v1/auth/google/status`: Returns `enabled: false`, `scopes: ["openid", "email", "profile"]`, and exact Preview callback URI when `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` are unset.
  - `/api/v1/auth/google/login?redirect=false`: Returns `503` cleanly when unconfigured.
  - `/api/v1/auth/logout`: Returns `200 OK`.
  - `/api/v1/auth/register`, `/api/v1/auth/login`, `/api/v1/auth/me`: Verified working against Neon PostgreSQL after migration.
  - `/login` and `/register`: HTTP `200`, compiled client chunks include `"Continue with Google"`.
  - **Real Google OAuth Browser Round-trip**: Pending `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` configuration in Vercel Preview (intentionally not fabricated).
