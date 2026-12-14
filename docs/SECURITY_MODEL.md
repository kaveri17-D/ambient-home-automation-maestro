# Security Model

- **Authentication:** JWT (`PyJWT` HS256) + bcrypt passwords + Google OAuth 2.0/OIDC PKCE S256 (externally blocked on Google Cloud credentials).
- **Isolation:** Per-user & household role checks (`owner`, `admin`, `member`, `guest` read-only) enforced on rooms, devices, integrations, and commands.
- **Secret Protection:** Hardware tokens/passwords encrypted at rest with Fernet (`secrets.py`), masked on all API reads, and never stored in browser `localStorage`.
- **Network & Physical Safety:** `is_authorized_local_host()` blocks `169.254.169.254` and public IP scanning; `is_high_risk_action()` blocks unconfirmed `lock/unlock`, `alarm/disarm`, and garage `cover/open_cover`.
