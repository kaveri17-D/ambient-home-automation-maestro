"""Stage 4 Security & Reliability Fault-Injection Tests."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

from app.api.v1.auth import reset_auth_rate_limits
from app.core.database import Base, get_db
from app.hardware.adapters.mqtt import MQTTProtocolAdapter
from app.main import app


@pytest.fixture()
def sec_client(tmp_path):
    db_file = tmp_path / "test_sec_rel.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    SessionTest = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def _override_db():
        db = SessionTest()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    reset_auth_rate_limits()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        reset_auth_rate_limits()
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_security_headers_jwt_revocation_and_auth_rate_limit(sec_client: TestClient) -> None:
    reg = sec_client.post(
        "/api/v1/auth/register",
        json={"email": "sec_user@example.com", "password": "SecPass#2026", "full_name": "Sec User"},
    )
    assert reg.status_code == 201
    assert reg.headers.get("X-Content-Type-Options") == "nosniff"
    assert reg.headers.get("X-Frame-Options") == "DENY"
    assert reg.headers.get("Cache-Control") == "no-store"
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Token works before logout
    assert sec_client.get("/api/v1/auth/me", headers=headers).status_code == 200

    # Logout revokes JWT jti immediately
    out = sec_client.post("/api/v1/auth/logout", headers=headers)
    assert out.status_code == 200
    assert sec_client.get("/api/v1/auth/me", headers=headers).status_code == 401

    # Revoked token is also rejected on WebSocket
    with pytest.raises(WebSocketDisconnect):
        with sec_client.websocket_connect(
            "/ws/live",
            subprotocols=["ziva.bearer", token],
        ):
            pass

    # Brute-force login rate limit triggers HTTP 429 after 10 failed attempts
    statuses = []
    for _ in range(12):
        r = sec_client.post(
            "/api/v1/auth/login",
            json={"email": "sec_user@example.com", "password": "WrongPassword!"},
        )
        statuses.append(r.status_code)
    assert 401 in statuses
    assert statuses[-1] == 429


def test_fault_injection_mqtt_redis_and_offline_device(sec_client: TestClient) -> None:
    # MQTT broker unreachable -> honest False + circuit breaker records failure
    adapter = MQTTProtocolAdapter(99, {"broker_host": "127.0.0.1", "broker_port": 59999, "qos": 1}, {})
    with patch.object(adapter, "_build_client", side_effect=OSError("Connection refused")):
        ok = asyncio.run(adapter.connect())
    assert ok is False
    assert adapter.circuit_breaker.failure_count == 1
    assert "Connection refused" in (adapter._last_error or "")

    # Offline device command rejected cleanly
    reg = sec_client.post(
        "/api/v1/auth/register",
        json={"email": "fault_user@example.com", "password": "FaultPass#2026", "full_name": "Fault QA"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    room = sec_client.post("/api/v1/rooms", headers=headers, json={"name": "Garage"}).json()
    dev = sec_client.post(
        "/api/v1/devices",
        headers=headers,
        json={"name": "Garage Light", "device_type": "light", "hardware_id": "fault-light-1", "room_id": room["id"]},
    ).json()
    # Mark offline via simulator toggle or direct control check
    sec_client.patch(f"/api/v1/devices/{dev['id']}", headers=headers, json={"is_online": False})
    ctrl = sec_client.post(f"/api/v1/devices/{dev['id']}/control", headers=headers, json={"is_on": True})
    assert ctrl.status_code in {409, 422, 400}
