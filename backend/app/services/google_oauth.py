"""Google OAuth 2.0 / OpenID Connect service for Ziva authentication."""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode, urlparse

import anyio
import httpx
import jwt
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import create_access_token
from app.models.domain import User, UserOAuthIdentity

logger = logging.getLogger(__name__)

GOOGLE_PROVIDER = "google"
GOOGLE_AUTHORIZATION_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_SCOPES: tuple[str, ...] = ("openid", "email", "profile")
GOOGLE_ALLOWED_ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})

OAUTH_STATE_COOKIE_NAME = "ziva_google_oauth"
OAUTH_HANDOFF_COOKIE_NAME = "ziva_oauth_handoff"
OAUTH_STATE_TTL_SECONDS = 600
OAUTH_HANDOFF_TTL_SECONDS = 120
OAUTH_COOKIE_PATH = "/api/v1/auth"

_HANDOFF_JTI_LOCK = threading.Lock()
_CONSUMED_HANDOFF_JTIS: dict[str, float] = {}


def _consume_handoff_jti(jti: str, *, exp_ts: float) -> bool:
    """Record a single-use handoff JTI; returns False if already consumed."""
    now_ts = datetime.now(UTC).timestamp()
    with _HANDOFF_JTI_LOCK:
        expired = [k for k, expires_at in _CONSUMED_HANDOFF_JTIS.items() if expires_at < now_ts]
        for k in expired:
            _CONSUMED_HANDOFF_JTIS.pop(k, None)
        if jti in _CONSUMED_HANDOFF_JTIS:
            return False
        _CONSUMED_HANDOFF_JTIS[jti] = exp_ts
        return True


class GoogleOAuthError(Exception):
    """Base error for Google OAuth flow failures."""

    def __init__(self, message: str, *, code: str = "oauth_failed", status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class GoogleOAuthNotConfiguredError(GoogleOAuthError):
    def __init__(self) -> None:
        super().__init__(
            "Google sign-in is not configured on this server yet.",
            code="google_not_configured",
            status_code=503,
        )


class GoogleOAuthStateError(GoogleOAuthError):
    def __init__(self, message: str = "Invalid or expired Google sign-in session.") -> None:
        super().__init__(message, code="invalid_state", status_code=400)


class GoogleOAuthProviderError(GoogleOAuthError):
    def __init__(
        self,
        message: str = "Google authentication service is temporarily unavailable.",
        *,
        code: str = "provider_unavailable",
        status_code: int = 502,
    ) -> None:
        super().__init__(message, code=code, status_code=status_code)


class GoogleOAuthVerificationError(GoogleOAuthError):
    def __init__(self, message: str, *, code: str = "invalid_id_token") -> None:
        super().__init__(message, code=code, status_code=401)


class GoogleOAuthAccountError(GoogleOAuthError):
    def __init__(self, message: str, *, code: str = "account_conflict", status_code: int = 409) -> None:
        super().__init__(message, code=code, status_code=status_code)


@dataclass(frozen=True, slots=True)
class GoogleAuthorizationStart:
    authorization_url: str
    redirect_uri: str
    cookie_value: str
    secure_cookie: bool


@dataclass(frozen=True, slots=True)
class VerifiedGoogleIdentity:
    subject: str
    email: str
    email_verified: bool
    full_name: str
    avatar_url: str | None


@dataclass(frozen=True, slots=True)
class VerifiedOAuthSessionCookie:
    oidc_nonce: str
    code_verifier: str
    redirect_uri: str
    frontend_origin: str
    return_path: str


def is_https_origin(origin_or_url: str) -> bool:
    return urlparse(origin_or_url).scheme == "https"


def resolve_request_origin(headers: Any, url: Any) -> str:
    """Resolve external origin cleanly behind Vercel/reverse proxies."""
    proto_raw = headers.get("x-forwarded-proto") or url.scheme or "http"
    scheme = str(proto_raw).split(",")[0].strip().lower()
    if scheme not in {"http", "https"}:
        scheme = "http"

    host_raw = headers.get("x-forwarded-host") or headers.get("host") or url.netloc
    host = str(host_raw).split(",")[0].strip()
    return f"{scheme}://{host}" if host else str(url).rstrip("/")


def resolve_redirect_uri(settings: Settings, request_origin: str) -> str:
    configured = settings.GOOGLE_REDIRECT_URI.strip()
    if configured:
        return configured
    return f"{request_origin.rstrip('/')}{settings.API_V1_PREFIX}/auth/google/callback"


def sanitize_return_path(raw_path: str | None) -> str:
    if raw_path in {"/login", "/register"}:
        return raw_path
    return "/login"


def _allowed_frontend_origins(settings: Settings, request_origin: str) -> set[str]:
    allowed = {origin.rstrip("/") for origin in settings.cors_origin_list if origin.strip()}
    if settings.FRONTEND_URL.strip():
        allowed.add(settings.FRONTEND_URL.strip().rstrip("/"))
    if request_origin.strip():
        allowed.add(request_origin.strip().rstrip("/"))
    return allowed


def resolve_frontend_origin(
    settings: Settings,
    *,
    request_origin: str,
    requested_origin: str | None = None,
) -> str:
    """Resolve an allowlisted frontend origin, preventing open redirects."""
    allowed = _allowed_frontend_origins(settings, request_origin)
    if requested_origin:
        parsed = urlparse(requested_origin.strip())
        candidate = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
        if parsed.scheme in {"http", "https"} and candidate in allowed:
            return candidate
    if settings.FRONTEND_URL.strip() and request_origin.startswith("http://localhost:8000"):
        return settings.FRONTEND_URL.strip().rstrip("/")
    if settings.FRONTEND_URL.strip() and request_origin.startswith("http://127.0.0.1:8000"):
        return settings.FRONTEND_URL.strip().rstrip("/")
    return request_origin.rstrip("/")


def _generate_pkce_pair() -> tuple[str, str]:
    """Generate RFC 7636 S256 code_verifier and code_challenge."""
    code_verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return code_verifier, code_challenge


def build_google_authorization(
    settings: Settings,
    *,
    request_origin: str,
    requested_frontend_origin: str | None = None,
    return_path: str | None = None,
) -> GoogleAuthorizationStart:
    """Create PKCE, CSRF state, and OIDC nonce bundle for Google OAuth start."""
    if not settings.google_oauth_configured:
        raise GoogleOAuthNotConfiguredError()

    redirect_uri = resolve_redirect_uri(settings, request_origin)
    frontend_origin = resolve_frontend_origin(
        settings,
        request_origin=request_origin,
        requested_origin=requested_frontend_origin,
    )
    safe_return_path = sanitize_return_path(return_path)

    csrf_nonce = secrets.token_urlsafe(24)
    oidc_nonce = secrets.token_urlsafe(24)
    code_verifier, code_challenge = _generate_pkce_pair()

    now = datetime.now(UTC)
    exp = now + timedelta(seconds=OAUTH_STATE_TTL_SECONDS)

    state_token = jwt.encode(
        {
            "aud": "ziva_google_oauth_state",
            "iat": now,
            "exp": exp,
            "csrf": csrf_nonce,
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )

    cookie_value = jwt.encode(
        {
            "aud": "ziva_google_oauth_cookie",
            "iat": now,
            "exp": exp,
            "csrf": csrf_nonce,
            "oidc_nonce": oidc_nonce,
            "code_verifier": code_verifier,
            "redirect_uri": redirect_uri,
            "frontend_origin": frontend_origin,
            "return_path": safe_return_path,
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )

    query = urlencode(
        {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(GOOGLE_SCOPES),
            "state": state_token,
            "nonce": oidc_nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
    )
    return GoogleAuthorizationStart(
        authorization_url=f"{GOOGLE_AUTHORIZATION_URL}?{query}",
        redirect_uri=redirect_uri,
        cookie_value=cookie_value,
        secure_cookie=is_https_origin(request_origin) or settings.ENVIRONMENT in {"staging", "production"},
    )


def decode_oauth_cookie_fallback(
    settings: Settings,
    *,
    cookie_value: str | None,
    request_origin: str,
) -> tuple[str, str]:
    """Extract safe redirect target when Google returns an error before verification."""
    default_origin = resolve_frontend_origin(settings, request_origin=request_origin)
    if not cookie_value:
        return default_origin, "/login"
    try:
        payload = jwt.decode(
            cookie_value,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            audience="ziva_google_oauth_cookie",
        )
    except jwt.PyJWTError:
        return default_origin, "/login"

    candidate_origin = payload.get("frontend_origin")
    safe_origin = resolve_frontend_origin(
        settings,
        request_origin=request_origin,
        requested_origin=candidate_origin if isinstance(candidate_origin, str) else None,
    )
    safe_path = sanitize_return_path(
        payload.get("return_path") if isinstance(payload.get("return_path"), str) else None
    )
    return safe_origin, safe_path


def verify_oauth_state_and_cookie(
    settings: Settings,
    *,
    state_param: str | None,
    cookie_value: str | None,
    request_origin: str,
) -> VerifiedOAuthSessionCookie:
    """Verify signed OAuth state parameter against HttpOnly cookie CSRF binding."""
    if not state_param or not cookie_value:
        raise GoogleOAuthStateError("Missing OAuth state or browser verification cookie.")

    try:
        state_payload = jwt.decode(
            state_param,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            audience="ziva_google_oauth_state",
        )
        cookie_payload = jwt.decode(
            cookie_value,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            audience="ziva_google_oauth_cookie",
        )
    except jwt.PyJWTError as exc:
        raise GoogleOAuthStateError("Invalid or expired OAuth verification state.") from exc

    state_csrf = str(state_payload.get("csrf") or "")
    cookie_csrf = str(cookie_payload.get("csrf") or "")
    if not state_csrf or not cookie_csrf or not secrets.compare_digest(state_csrf, cookie_csrf):
        raise GoogleOAuthStateError("OAuth CSRF state mismatch.")

    oidc_nonce = str(cookie_payload.get("oidc_nonce") or "")
    code_verifier = str(cookie_payload.get("code_verifier") or "")
    redirect_uri = str(cookie_payload.get("redirect_uri") or "")
    if not oidc_nonce or not code_verifier or not redirect_uri:
        raise GoogleOAuthStateError("Incomplete OAuth verification cookie.")

    safe_origin = resolve_frontend_origin(
        settings,
        request_origin=request_origin,
        requested_origin=(
            str(cookie_payload.get("frontend_origin"))
            if cookie_payload.get("frontend_origin")
            else None
        ),
    )
    safe_path = sanitize_return_path(
        str(cookie_payload.get("return_path")) if cookie_payload.get("return_path") else None
    )
    return VerifiedOAuthSessionCookie(
        oidc_nonce=oidc_nonce,
        code_verifier=code_verifier,
        redirect_uri=redirect_uri,
        frontend_origin=safe_origin,
        return_path=safe_path,
    )


async def exchange_code_for_google_id_token(
    settings: Settings,
    *,
    code: str,
    code_verifier: str,
    redirect_uri: str,
) -> str:
    """Exchange Google authorization code for an OIDC id_token using PKCE."""
    if not settings.google_oauth_configured:
        raise GoogleOAuthNotConfiguredError()

    payload = {
        "code": code,
        "client_id": settings.GOOGLE_CLIENT_ID,
        "client_secret": settings.GOOGLE_CLIENT_SECRET,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
        "code_verifier": code_verifier,
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                GOOGLE_TOKEN_URL,
                data=payload,
                headers={"Accept": "application/json"},
            )
    except (httpx.TimeoutException, httpx.RequestError) as exc:
        logger.warning("Google OAuth token exchange network failure: %s", type(exc).__name__)
        raise GoogleOAuthProviderError(
            "Unable to reach Google authentication servers. Please try again."
        ) from exc

    if response.status_code >= 500:
        logger.warning("Google OAuth token endpoint returned %s", response.status_code)
        raise GoogleOAuthProviderError(
            "Google authentication servers returned an error. Please try again."
        )

    if response.status_code != 200:
        logger.warning("Google OAuth token exchange rejected with status %s", response.status_code)
        raise GoogleOAuthVerificationError(
            "Google authorization code was rejected or expired.",
            code="token_exchange_failed",
        )

    try:
        token_data = response.json()
    except ValueError as exc:
        raise GoogleOAuthProviderError("Invalid response from Google token endpoint.") from exc

    raw_id_token = str(token_data.get("id_token") or "").strip()
    if not raw_id_token:
        raise GoogleOAuthVerificationError("Google did not return an OpenID Connect ID token.")
    return raw_id_token


async def verify_google_id_token(
    settings: Settings,
    *,
    raw_id_token: str,
    expected_nonce: str,
) -> VerifiedGoogleIdentity:
    """Cryptographically verify a Google ID token and validate all security claims."""
    if not settings.GOOGLE_CLIENT_ID:
        raise GoogleOAuthNotConfiguredError()

    def _verify_sync() -> dict[str, Any]:
        req = google_requests.Request()
        return dict(
            google_id_token.verify_oauth2_token(
                raw_id_token,
                req,
                audience=settings.GOOGLE_CLIENT_ID,
            )
        )

    try:
        claims = await anyio.to_thread.run_sync(_verify_sync)
    except Exception as exc:
        logger.warning("Google ID token verification failed: %s", type(exc).__name__)
        raise GoogleOAuthVerificationError("Google ID token signature or claims invalid.") from exc

    issuer = str(claims.get("iss") or "").strip()
    if issuer not in GOOGLE_ALLOWED_ISSUERS:
        raise GoogleOAuthVerificationError("Unexpected Google ID token issuer.")

    aud = claims.get("aud")
    if isinstance(aud, list):
        valid_aud = settings.GOOGLE_CLIENT_ID in aud
    else:
        valid_aud = str(aud or "") == settings.GOOGLE_CLIENT_ID
    if not valid_aud:
        raise GoogleOAuthVerificationError("Google ID token audience mismatch.")

    exp_raw = claims.get("exp")
    if exp_raw is not None:
        try:
            exp_ts = float(exp_raw)
        except (TypeError, ValueError) as exc:
            raise GoogleOAuthVerificationError("Invalid expiration claim on Google ID token.") from exc
        if exp_ts < datetime.now(UTC).timestamp():
            raise GoogleOAuthVerificationError("Google ID token has expired.")

    token_nonce = str(claims.get("nonce") or "")
    if not expected_nonce or not token_nonce or not secrets.compare_digest(token_nonce, expected_nonce):
        raise GoogleOAuthVerificationError("Google ID token nonce mismatch.")

    subject = str(claims.get("sub") or "").strip()
    if not subject:
        raise GoogleOAuthVerificationError("Google ID token missing subject identifier.")

    email = str(claims.get("email") or "").strip().lower()
    if not email:
        raise GoogleOAuthVerificationError("Google account did not provide an email address.")

    if claims.get("email_verified") is not True:
        raise GoogleOAuthVerificationError(
            "Your Google email address must be verified before signing in.",
            code="email_unverified",
        )

    raw_name = str(claims.get("name") or "").strip()
    if not raw_name:
        given = str(claims.get("given_name") or "").strip()
        family = str(claims.get("family_name") or "").strip()
        raw_name = f"{given} {family}".strip()
    if len(raw_name) < 2:
        raw_name = email.split("@", 1)[0][:120] or "Ziva User"
    if len(raw_name) < 2:
        raw_name = "Ziva User"
    full_name = raw_name[:120]

    picture_raw = claims.get("picture")
    avatar_url: str | None = None
    if isinstance(picture_raw, str) and picture_raw.startswith("https://"):
        avatar_url = picture_raw[:500]

    return VerifiedGoogleIdentity(
        subject=subject,
        email=email,
        email_verified=True,
        full_name=full_name,
        avatar_url=avatar_url,
    )


def resolve_or_link_google_user(
    db: Session,
    *,
    identity_info: VerifiedGoogleIdentity,
) -> User:
    """Resolve existing Google user, safely link verified email user, or create new user."""
    existing_identity = db.scalar(
        select(UserOAuthIdentity).where(
            UserOAuthIdentity.provider == GOOGLE_PROVIDER,
            UserOAuthIdentity.provider_subject == identity_info.subject,
        )
    )
    if existing_identity is not None:
        user = db.get(User, existing_identity.user_id)
        if user is None or not user.is_active:
            raise GoogleOAuthAccountError(
                "This Ziva account is inactive.",
                code="account_inactive",
                status_code=403,
            )
        changed = False
        if existing_identity.email != identity_info.email:
            existing_identity.email = identity_info.email
            changed = True
        if not existing_identity.email_verified:
            existing_identity.email_verified = True
            changed = True
        if identity_info.avatar_url and existing_identity.avatar_url != identity_info.avatar_url:
            existing_identity.avatar_url = identity_info.avatar_url
            changed = True
        if changed:
            db.commit()
            db.refresh(user)
        return user

    existing_user = db.scalar(
        select(User).where(func.lower(User.email) == identity_info.email.lower())
    )
    if existing_user is not None:
        if not existing_user.is_active:
            raise GoogleOAuthAccountError(
                "This Ziva account is inactive.",
                code="account_inactive",
                status_code=403,
            )
        prior_google_link = db.scalar(
            select(UserOAuthIdentity).where(
                UserOAuthIdentity.user_id == existing_user.id,
                UserOAuthIdentity.provider == GOOGLE_PROVIDER,
            )
        )
        if prior_google_link is not None:
            if prior_google_link.provider_subject != identity_info.subject:
                raise GoogleOAuthAccountError(
                    "This email is already linked to a different Google account.",
                    code="account_conflict",
                    status_code=409,
                )
            return existing_user

        linked_identity = UserOAuthIdentity(
            user_id=existing_user.id,
            provider=GOOGLE_PROVIDER,
            provider_subject=identity_info.subject,
            email=identity_info.email,
            email_verified=True,
            avatar_url=identity_info.avatar_url,
        )
        db.add(linked_identity)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise GoogleOAuthAccountError(
                "Unable to link Google identity safely due to a conflicting account.",
                code="account_conflict",
                status_code=409,
            ) from exc
        db.refresh(existing_user)
        return existing_user

    new_user = User(
        email=identity_info.email,
        full_name=identity_info.full_name,
        hashed_password=None,
        role="admin",
        is_active=True,
    )
    db.add(new_user)
    try:
        db.flush()
        db.add(
            UserOAuthIdentity(
                user_id=new_user.id,
                provider=GOOGLE_PROVIDER,
                provider_subject=identity_info.subject,
                email=identity_info.email,
                email_verified=True,
                avatar_url=identity_info.avatar_url,
            )
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise GoogleOAuthAccountError(
            "Unable to register Google account due to a duplicate identity.",
            code="account_conflict",
            status_code=409,
        ) from exc
    db.refresh(new_user)
    return new_user


def create_oauth_handoff_cookie_value(settings: Settings, *, user: User) -> str:
    """Create short-lived HttpOnly cookie token for zero-token-in-URL session handoff."""
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user.id),
            "aud": "ziva_oauth_handoff",
            "jti": secrets.token_urlsafe(16),
            "iat": now,
            "exp": now + timedelta(seconds=OAUTH_HANDOFF_TTL_SECONDS),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


def exchange_oauth_handoff_cookie(
    settings: Settings,
    db: Session,
    *,
    cookie_value: str | None,
) -> tuple[User, str]:
    """Validate short-lived OAuth handoff cookie and issue standard Ziva JWT."""
    if not cookie_value:
        raise GoogleOAuthVerificationError(
            "No Google sign-in session is ready to exchange.",
            code="missing_handoff",
        )
    try:
        payload = jwt.decode(
            cookie_value,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            audience="ziva_oauth_handoff",
        )
        user_id = int(payload["sub"])
        jti = str(payload.get("jti") or "").strip()
        exp_ts = float(payload["exp"])
    except (jwt.PyJWTError, KeyError, TypeError, ValueError) as exc:
        raise GoogleOAuthVerificationError(
            "Google sign-in handoff session has expired. Please try again.",
            code="expired_handoff",
        ) from exc

    if not jti or not _consume_handoff_jti(jti, exp_ts=exp_ts):
        raise GoogleOAuthVerificationError(
            "Google sign-in handoff token has already been used.",
            code="replayed_handoff",
        )

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise GoogleOAuthAccountError(
            "User account is unavailable or inactive.",
            code="account_inactive",
            status_code=403,
        )

    access_token = create_access_token(
        subject=user.id,
        extra_claims={"role": user.role, "email": user.email},
    )
    return user, access_token
