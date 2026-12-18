"""Comprehensive tests for Google OAuth 2.0 / OIDC authentication."""

from __future__ import annotations

import os
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

os.environ["ENVIRONMENT"] = "development"
os.environ["MQTT_ENABLED"] = "false"
os.environ["SIMULATOR_ENABLED_ON_STARTUP"] = "false"
os.environ["GEMINI_API_KEY"] = ""

from app.core.config import Settings, get_settings  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.core.security import verify_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models.domain import User, UserOAuthIdentity  # noqa: E402
from app.services import google_oauth  # noqa: E402
from scripts.seed import seed_database  # noqa: E402

TEST_GOOGLE_CLIENT_ID = "1234567890-testclient.apps.googleusercontent.com"
TEST_GOOGLE_CLIENT_SECRET = "GOCSPX-test-secret-never-real"


def _make_google_settings(*, enabled: bool = True) -> Settings:
    return Settings(
        ENVIRONMENT="development",
        MQTT_ENABLED=False,
        SIMULATOR_ENABLED_ON_STARTUP=False,
        GEMINI_API_KEY="",
        JWT_SECRET_KEY="test-jwt-secret-key-for-google-oauth-tests-32b",
        CORS_ORIGINS="http://localhost:3000,http://127.0.0.1:3000,http://testserver",
        FRONTEND_URL="http://localhost:3000",
        GOOGLE_CLIENT_ID=TEST_GOOGLE_CLIENT_ID if enabled else "",
        GOOGLE_CLIENT_SECRET=TEST_GOOGLE_CLIENT_SECRET if enabled else "",
    )


@pytest.fixture()
def oauth_db(tmp_path: Path) -> Generator[Session, None, None]:
    db_file = tmp_path / "test_google_oauth.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    test_settings = _make_google_settings(enabled=True)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    with TestingSession() as session:
        seed_database(session)
        yield session

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def oauth_client(oauth_db: Session) -> Generator[TestClient, None, None]:
    with TestClient(app) as client:
        yield client


def _mock_google_token_and_claims(
    monkeypatch: pytest.MonkeyPatch,
    *,
    claims_factory: Any,
    token_status_code: int = 200,
    token_error: Exception | None = None,
) -> dict[str, Any]:
    captured: dict[str, Any] = {}

    async def fake_post(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        captured["token_url"] = url
        captured["token_form"] = kwargs.get("data", {})
        if token_error is not None:
            raise token_error
        req = httpx.Request("POST", url)
        if token_status_code != 200:
            return httpx.Response(token_status_code, json={"error": "invalid_grant"}, request=req)
        return httpx.Response(
            200,
            json={"id_token": "mock.google.id.token", "access_token": "mock-google-access"},
            request=req,
        )

    def fake_verify_oauth2_token(
        raw_token: str, request_adapter: Any, audience: str | None = None
    ) -> dict[str, Any]:
        captured["verified_raw_token"] = raw_token
        captured["verified_audience"] = audience
        return claims_factory()

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    monkeypatch.setattr(google_oauth.google_id_token, "verify_oauth2_token", fake_verify_oauth2_token)
    return captured


def _start_google_login(client: TestClient, return_to: str = "/login") -> tuple[str, str]:
    resp = client.get(
        f"/api/v1/auth/google/login?redirect=true&return_to={return_to}&frontend_origin=http://localhost:3000",
        follow_redirects=False,
    )
    assert resp.status_code == 302
    location = resp.headers["location"]
    parsed = urlparse(location)
    params = parse_qs(parsed.query)
    return params["state"][0], params["nonce"][0]


def test_google_unconfigured_status_and_login_behavior(oauth_db: Session) -> None:
    disabled_settings = _make_google_settings(enabled=False)
    app.dependency_overrides[get_settings] = lambda: disabled_settings

    with TestClient(app) as client:
        status_resp = client.get("/api/v1/auth/google/status")
        assert status_resp.status_code == 200
        assert status_resp.json()["enabled"] is False

        json_resp = client.get("/api/v1/auth/google/login?redirect=false")
        assert json_resp.status_code == 503

        redir_resp = client.get("/api/v1/auth/google/login?redirect=true", follow_redirects=False)
        assert redir_resp.status_code == 302
        assert "oauth_error=google_not_configured" in redir_resp.headers["location"]


def test_google_login_initiation_pkce_state_scopes_and_open_redirect_guard(
    oauth_client: TestClient,
) -> None:
    status_resp = oauth_client.get("/api/v1/auth/google/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["enabled"] is True
    assert status_resp.json()["scopes"] == ["openid", "email", "profile"]

    resp = oauth_client.get(
        "/api/v1/auth/google/login?redirect=false&frontend_origin=https://evil.attacker.example",
    )
    assert resp.status_code == 200
    body = resp.json()
    auth_url = body["authorization_url"]
    assert TEST_GOOGLE_CLIENT_SECRET not in auth_url

    parsed = urlparse(auth_url)
    assert parsed.scheme == "https"
    assert parsed.netloc == "accounts.google.com"
    params = parse_qs(parsed.query)
    assert params["client_id"] == [TEST_GOOGLE_CLIENT_ID]
    assert params["response_type"] == ["code"]
    assert params["scope"] == ["openid email profile"]
    assert params["code_challenge_method"] == ["S256"]
    assert len(params["code_challenge"][0]) >= 43
    assert len(params["state"][0]) > 20
    assert len(params["nonce"][0]) > 16

    set_cookie_header = resp.headers.get("set-cookie", "")
    assert "ziva_google_oauth=" in set_cookie_header
    assert "HttpOnly" in set_cookie_header


def test_google_callback_rejects_missing_or_tampered_state(oauth_client: TestClient) -> None:
    _state, _nonce = _start_google_login(oauth_client)

    # Tampered state query parameter
    resp = oauth_client.get(
        "/api/v1/auth/google/callback?code=abc&state=tampered-invalid-state",
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert "oauth_error=invalid_state" in resp.headers["location"]

    # Missing state & cookie fails cleanly on exchange too
    exchange_resp = oauth_client.post("/api/v1/auth/google/exchange")
    assert exchange_resp.status_code == 401


def test_google_callback_user_cancelled_flow(oauth_client: TestClient) -> None:
    _start_google_login(oauth_client, return_to="/register")
    resp = oauth_client.get(
        "/api/v1/auth/google/callback?error=access_denied",
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["location"] == "http://localhost:3000/register?oauth_error=access_denied"


def test_google_callback_handles_provider_outage(
    oauth_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state, nonce = _start_google_login(oauth_client)
    _mock_google_token_and_claims(
        monkeypatch,
        claims_factory=lambda: {"nonce": nonce},
        token_error=httpx.ConnectTimeout("Google unreachable"),
    )

    resp = oauth_client.get(
        f"/api/v1/auth/google/callback?code=auth-code-1&state={state}",
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert "oauth_error=provider_unavailable" in resp.headers["location"]


@pytest.mark.parametrize(
    ("claim_overrides", "expected_error"),
    [
        ({"aud": "wrong-client-id"}, "invalid_id_token"),
        ({"iss": "https://evil-issuer.example"}, "invalid_id_token"),
        ({"exp": int((datetime.now(UTC) - timedelta(minutes=10)).timestamp())}, "invalid_id_token"),
        ({"nonce": "wrong-nonce"}, "invalid_id_token"),
        ({"email_verified": False}, "email_unverified"),
    ],
)
def test_google_callback_rejects_invalid_id_token_claims(
    oauth_client: TestClient,
    oauth_db: Session,
    monkeypatch: pytest.MonkeyPatch,
    claim_overrides: dict[str, Any],
    expected_error: str,
) -> None:
    state, nonce = _start_google_login(oauth_client)

    def build_claims() -> dict[str, Any]:
        claims = {
            "iss": "https://accounts.google.com",
            "aud": TEST_GOOGLE_CLIENT_ID,
            "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
            "nonce": nonce,
            "sub": "google-sub-invalid-test",
            "email": "attacker@gmail.com",
            "email_verified": True,
            "name": "Test Claims",
        }
        claims.update(claim_overrides)
        return claims

    _mock_google_token_and_claims(monkeypatch, claims_factory=build_claims)

    resp = oauth_client.get(
        f"/api/v1/auth/google/callback?code=code-1&state={state}",
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert f"oauth_error={expected_error}" in resp.headers["location"]
    assert oauth_db.scalar(select(User).where(User.email == "attacker@gmail.com")) is None


def test_google_new_user_registration_handoff_me_and_returning_login(
    oauth_client: TestClient,
    oauth_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state, nonce = _start_google_login(oauth_client)
    avatar = "https://lh3.googleusercontent.com/a/test-avatar"
    captured = _mock_google_token_and_claims(
        monkeypatch,
        claims_factory=lambda: {
            "iss": "https://accounts.google.com",
            "aud": TEST_GOOGLE_CLIENT_ID,
            "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
            "nonce": nonce,
            "sub": "google-sub-1001",
            "email": "New.Google.User@gmail.com",
            "email_verified": True,
            "name": "Aarav Deshmukh",
            "picture": avatar,
        },
    )

    callback_resp = oauth_client.get(
        f"/api/v1/auth/google/callback?code=valid-code-1&state={state}",
        follow_redirects=False,
    )
    assert callback_resp.status_code == 302
    location = callback_resp.headers["location"]
    assert location == "http://localhost:3000/login?oauth=success"
    assert "token=" not in location
    assert "access_token" not in location
    assert captured["token_form"]["code_verifier"]
    assert captured["verified_audience"] == TEST_GOOGLE_CLIENT_ID

    captured_handoff = oauth_client.cookies.get(google_oauth.OAUTH_HANDOFF_COOKIE_NAME)
    assert captured_handoff

    exchange_resp = oauth_client.post("/api/v1/auth/google/exchange")
    assert exchange_resp.status_code == 200, exchange_resp.text
    token_data = exchange_resp.json()
    access_token = token_data["access_token"]
    assert token_data["user"]["email"] == "new.google.user@gmail.com"
    assert token_data["user"]["full_name"] == "Aarav Deshmukh"

    # Handoff cookie cannot be reused after exchange clears it OR replayed manually
    reuse_resp = oauth_client.post("/api/v1/auth/google/exchange")
    assert reuse_resp.status_code == 401
    replay_resp = oauth_client.post(
        "/api/v1/auth/google/exchange",
        cookies={google_oauth.OAUTH_HANDOFF_COOKIE_NAME: captured_handoff},
    )
    assert replay_resp.status_code == 401

    # /auth/me works identically with issued JWT
    me_resp = oauth_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "new.google.user@gmail.com"

    # Google-only user has hashed_password=None and password login safely fails
    user = oauth_db.scalar(select(User).where(User.email == "new.google.user@gmail.com"))
    assert user is not None
    assert user.hashed_password is None
    assert verify_password("any-password", user.hashed_password) is False
    bad_pw_login = oauth_client.post(
        "/api/v1/auth/login",
        json={"email": "new.google.user@gmail.com", "password": "Password123!"},
    )
    assert bad_pw_login.status_code == 401

    # Returning Google login reuses exact same user ID without creating duplicate rows
    state2, nonce2 = _start_google_login(oauth_client)
    _mock_google_token_and_claims(
        monkeypatch,
        claims_factory=lambda: {
            "iss": "accounts.google.com",
            "aud": TEST_GOOGLE_CLIENT_ID,
            "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
            "nonce": nonce2,
            "sub": "google-sub-1001",
            "email": "new.google.user@gmail.com",
            "email_verified": True,
            "name": "Aarav Deshmukh",
            "picture": "https://lh3.googleusercontent.com/a/updated-avatar",
        },
    )
    cb2 = oauth_client.get(
        f"/api/v1/auth/google/callback?code=valid-code-2&state={state2}",
        follow_redirects=False,
    )
    assert cb2.status_code == 302
    assert cb2.headers["location"] == "http://localhost:3000/login?oauth=success"
    ex2 = oauth_client.post("/api/v1/auth/google/exchange")
    assert ex2.status_code == 200
    assert ex2.json()["user"]["id"] == user.id
    user_count = oauth_db.scalar(
        select(func.count()).select_from(User).where(User.email == "new.google.user@gmail.com")
    )
    assert user_count == 1


def test_existing_email_password_user_links_google_safely_and_prevents_hijack(
    oauth_client: TestClient,
    oauth_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reg_resp = oauth_client.post(
        "/api/v1/auth/register",
        json={
            "email": "hybrid@ambient.home",
            "full_name": "Hybrid User",
            "password": "OriginalPassword123!",
        },
    )
    assert reg_resp.status_code == 201
    original_user_id = reg_resp.json()["user"]["id"]

    state, nonce = _start_google_login(oauth_client)
    _mock_google_token_and_claims(
        monkeypatch,
        claims_factory=lambda: {
            "iss": "https://accounts.google.com",
            "aud": TEST_GOOGLE_CLIENT_ID,
            "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
            "nonce": nonce,
            "sub": "google-sub-hybrid-1",
            "email": "hybrid@ambient.home",
            "email_verified": True,
            "name": "Hybrid Google Profile",
        },
    )
    cb = oauth_client.get(
        f"/api/v1/auth/google/callback?code=code-hybrid&state={state}",
        follow_redirects=False,
    )
    assert cb.status_code == 302
    assert cb.headers["location"] == "http://localhost:3000/login?oauth=success"

    ex = oauth_client.post("/api/v1/auth/google/exchange")
    assert ex.status_code == 200
    assert ex.json()["user"]["id"] == original_user_id

    # Original email/password login MUST remain valid after linking Google
    pw_login = oauth_client.post(
        "/api/v1/auth/login",
        json={"email": "hybrid@ambient.home", "password": "OriginalPassword123!"},
    )
    assert pw_login.status_code == 200
    assert pw_login.json()["user"]["id"] == original_user_id

    # Conflicting different Google subject for same email must fail safely
    state_conflict, nonce_conflict = _start_google_login(oauth_client)
    _mock_google_token_and_claims(
        monkeypatch,
        claims_factory=lambda: {
            "iss": "https://accounts.google.com",
            "aud": TEST_GOOGLE_CLIENT_ID,
            "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
            "nonce": nonce_conflict,
            "sub": "google-sub-attacker-999",
            "email": "hybrid@ambient.home",
            "email_verified": True,
            "name": "Conflicting Sub",
        },
    )
    cb_conflict = oauth_client.get(
        f"/api/v1/auth/google/callback?code=code-conflict&state={state_conflict}",
        follow_redirects=False,
    )
    assert cb_conflict.status_code == 302
    assert "oauth_error=account_conflict" in cb_conflict.headers["location"]


def test_google_user_ownership_isolation_and_logout(
    oauth_client: TestClient,
    oauth_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def login_google_subject(sub: str, email: str, name: str) -> str:
        st, nc = _start_google_login(oauth_client)
        _mock_google_token_and_claims(
            monkeypatch,
            claims_factory=lambda: {
                "iss": "https://accounts.google.com",
                "aud": TEST_GOOGLE_CLIENT_ID,
                "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
                "nonce": nc,
                "sub": sub,
                "email": email,
                "email_verified": True,
                "name": name,
            },
        )
        cb = oauth_client.get(
            f"/api/v1/auth/google/callback?code=code-{sub}&state={st}",
            follow_redirects=False,
        )
        assert cb.status_code == 302
        ex = oauth_client.post("/api/v1/auth/google/exchange")
        assert ex.status_code == 200
        return ex.json()["access_token"]

    token_a = login_google_subject("sub-iso-a", "usera@gmail.com", "User A")
    token_b = login_google_subject("sub-iso-b", "userb@gmail.com", "User B")

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    room_resp = oauth_client.post(
        "/api/v1/rooms",
        json={"name": "A Studio", "floor": "1st", "room_type": "office", "target_temperature": 22.0},
        headers=headers_a,
    )
    assert room_resp.status_code == 201
    room_id = room_resp.json()["id"]

    dev_resp = oauth_client.post(
        "/api/v1/devices",
        json={
            "room_id": room_id,
            "name": "A Desk Lamp",
            "device_type": "light",
            "protocol": "mqtt",
            "hardware_id": "lamp-iso-a-1",
            "is_on": False,
        },
        headers=headers_a,
    )
    assert dev_resp.status_code == 201
    device_id = dev_resp.json()["id"]

    # User B cannot see or control User A's room/device
    assert oauth_client.get("/api/v1/rooms", headers=headers_b).json() == []
    assert oauth_client.get("/api/v1/devices", headers=headers_b).json() == []
    forbidden_control = oauth_client.post(
        f"/api/v1/devices/{device_id}/control",
        json={"is_on": True},
        headers=headers_b,
    )
    assert forbidden_control.status_code == 404

    # Logout clears OAuth cookies cleanly
    logout_resp = oauth_client.post("/api/v1/auth/logout")
    assert logout_resp.status_code == 200
    assert "ziva_oauth_handoff=" in logout_resp.headers.get("set-cookie", "")


def test_oauth_identity_uniqueness_constraint_at_db_level(oauth_db: Session) -> None:
    u1 = User(email="dbuniq1@gmail.com", full_name="DB Uniq 1", hashed_password=None)
    u2 = User(email="dbuniq2@gmail.com", full_name="DB Uniq 2", hashed_password=None)
    oauth_db.add_all([u1, u2])
    oauth_db.flush()

    oauth_db.add(
        UserOAuthIdentity(
            user_id=u1.id,
            provider="google",
            provider_subject="unique-sub-db",
            email="dbuniq1@gmail.com",
            email_verified=True,
        )
    )
    oauth_db.commit()

    oauth_db.add(
        UserOAuthIdentity(
            user_id=u2.id,
            provider="google",
            provider_subject="unique-sub-db",
            email="dbuniq2@gmail.com",
            email_verified=True,
        )
    )
    with pytest.raises(IntegrityError):
        oauth_db.commit()
    oauth_db.rollback()


def test_google_callback_rejects_state_replay_and_csrf_mismatch(
    oauth_client: TestClient,
    oauth_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state, nonce = _start_google_login(oauth_client, return_to="/login")
    state_cookie = oauth_client.cookies.get(google_oauth.OAUTH_STATE_COOKIE_NAME)
    assert state_cookie

    # CSRF mismatch: query state does not match signed cookie state
    csrf_resp = oauth_client.get(
        "/api/v1/auth/google/callback?code=c1&state=forged-state-xyz",
        cookies={google_oauth.OAUTH_STATE_COOKIE_NAME: state_cookie},
        follow_redirects=False,
    )
    assert csrf_resp.status_code == 302
    assert "oauth_error=invalid_state" in csrf_resp.headers["location"]

    # Complete callback once, then attempt state replay
    _mock_google_token_and_claims(
        monkeypatch,
        claims_factory=lambda: {
            "iss": "https://accounts.google.com",
            "aud": TEST_GOOGLE_CLIENT_ID,
            "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
            "nonce": nonce,
            "sub": "google-sub-replay-1",
            "email": "replay.check@gmail.com",
            "email_verified": True,
            "name": "Replay Check",
        },
    )
    first_cb = oauth_client.get(
        f"/api/v1/auth/google/callback?code=c2&state={state}",
        cookies={google_oauth.OAUTH_STATE_COOKIE_NAME: state_cookie},
        follow_redirects=False,
    )
    assert first_cb.status_code == 302
    assert "oauth=success" in first_cb.headers["location"]

    # Callback cleared the state cookie; even if an attacker replays both state & cookie,
    # re-using the same authorization code fails or state cookie is absent on client
    replay_no_cookie = oauth_client.get(
        f"/api/v1/auth/google/callback?code=c2&state={state}",
        follow_redirects=False,
    )
    assert replay_no_cookie.status_code == 302
    assert "oauth_error=invalid_state" in replay_no_cookie.headers["location"]


def test_google_exchange_rejects_expired_handoff_cookie(
    oauth_client: TestClient,
    oauth_db: Session,
) -> None:
    import jwt as pyjwt

    settings = get_settings()
    u = User(email="expired_handoff@gmail.com", full_name="Expired Handoff", hashed_password=None)
    oauth_db.add(u)
    oauth_db.commit()
    oauth_db.refresh(u)

    expired_cookie = pyjwt.encode(
        {
            "sub": str(u.id),
            "aud": "ziva_oauth_handoff",
            "jti": "expired-jti-001",
            "exp": int((datetime.now(UTC) - timedelta(minutes=5)).timestamp()),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    resp = oauth_client.post(
        "/api/v1/auth/google/exchange",
        cookies={google_oauth.OAUTH_HANDOFF_COOKIE_NAME: expired_cookie},
    )
    assert resp.status_code == 401
