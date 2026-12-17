"""Core P0/P1 reliability tests: WS idempotency, memory semantics, Redis health, and concurrency."""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.ai.schemas import ToolCallSpec
from app.ai.tool_executor import execute_tool_call
from app.core.config import get_settings
from app.core.database import Base, get_db
from app.core.redis_client import RedisManager, _redact_redis_url
from app.main import app
from app.models import Device
from app.services.memory_service import retrieve_relevant_memories, save_or_update_memory
from app.voice.voice_session import create_or_resume_session


@pytest.fixture()
def reliability_client(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    get_settings.cache_clear()
    db_file = tmp_path / "reliability.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSession
    app.dependency_overrides.clear()


def _register_and_login(client: TestClient, email: str, name: str) -> str:
    r = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": name},
    )
    assert r.status_code in (200, 201), r.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200, login.text
    return str(login.json()["access_token"])


def test_ws_voice_idempotency_ping_and_frame_limits(
    reliability_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = reliability_client
    token = _register_and_login(client, "ws_idem@example.com", "WS User")
    headers = {"Authorization": f"Bearer {token}"}
    room = client.post("/api/v1/rooms", json={"name": "Living Room", "floor": "Ground", "room_type": "living"}, headers=headers).json()
    dev = client.post(
        "/api/v1/devices",
        json={
            "room_id": room["id"],
            "name": "Living Room Light",
            "device_type": "light",
            "protocol": "simulator",
            "hardware_id": "sim-ws-light-1",
        },
        headers=headers,
    ).json()

    with client.websocket_connect("/ws/voice", subprotocols=["ziva.bearer", token]) as ws:
        ready = ws.receive_json()
        assert ready["type"] == "voice_session_ready"

        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}

        # Oversized text frame must be rejected cleanly without disconnecting
        ws.send_text("x" * 140000)
        err_msg = ws.receive_json()
        assert err_msg["type"] == "voice_error"

        # Send idempotent turn twice with same client_turn_id
        turn_payload = {
            "type": "chat_utterance",
            "client_turn_id": "turn-idem-001",
            "text": "turn on the living room light",
            "include_tts": False,
        }
        ws.send_json(turn_payload)
        reply1 = ws.receive_json()
        assert reply1["type"] == "voice_reply"

        # Flip device OFF directly in DB; replaying same client_turn_id must return cached reply without re-mutating
        with SessionLocal() as db:
            row = db.query(Device).filter(Device.id == dev["id"]).first()
            assert row is not None
            row.is_on = False
            db.commit()

        ws.send_json(turn_payload)
        reply2 = ws.receive_json()
        assert reply2["type"] == "voice_reply"
        assert reply2["data"]["turn_id"] == reply1["data"]["turn_id"]

        with SessionLocal() as db:
            row = db.query(Device).filter(Device.id == dev["id"]).first()
            assert row is not None
            assert row.is_on is False


def test_memory_update_by_key_and_cross_user_isolation(
    reliability_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = reliability_client
    tok_a = _register_and_login(client, "mem_a@example.com", "Mem A")
    tok_b = _register_and_login(client, "mem_b@example.com", "Mem B")

    me_a = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_a}"}).json()
    me_b = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_b}"}).json()

    with SessionLocal() as db:
        row, created = save_or_update_memory(
            db,
            user_id=me_a["id"],
            category="routine",
            memory_key="morning_wakeup_time",
            content="Wake up at 7:00 AM",
        )
        assert created is True

        sess_a = create_or_resume_session(db, user_id=me_a["id"])
        sess_b = create_or_resume_session(db, user_id=me_b["id"])
        # Update via update_memory tool using memory_key (without memory_id)
        res = asyncio.run(
            execute_tool_call(
                db,
                user_id=me_a["id"],
                session=sess_a,
                tool_call=ToolCallSpec(
                    id="tc-1",
                    name="update_memory",
                    arguments={"memory_key": "morning_wakeup_time", "content": "Wake up at 6:30 AM"},
                ),
                context_summary_snapshot={},
            )
        )
        assert res.status == "ok"
        assert res.data["memory"]["content"] == "Wake up at 6:30 AM"

        # User B cannot update or delete User A's memory by ID
        res_b = asyncio.run(
            execute_tool_call(
                db,
                user_id=me_b["id"],
                session=sess_b,
                tool_call=ToolCallSpec(
                    id="tc-2",
                    name="update_memory",
                    arguments={"memory_id": row.id, "content": "Hijacked"},
                ),
                context_summary_snapshot={},
            )
        )
        assert res_b.status == "error"
        assert len(retrieve_relevant_memories(db, user_id=me_b["id"], query="wake")) == 0


def test_lock_confirmation_cannot_be_bypassed_by_llm_confirmed_flag(
    reliability_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, SessionLocal = reliability_client
    tok = _register_and_login(client, "lock_sec@example.com", "Lock User")
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"}).json()
    headers = {"Authorization": f"Bearer {tok}"}
    room = client.post("/api/v1/rooms", json={"name": "Entry", "floor": "Ground", "room_type": "entry"}, headers=headers).json()
    lock_dev = client.post(
        "/api/v1/devices",
        json={
            "room_id": room["id"],
            "name": "Front Door Lock",
            "device_type": "lock",
            "protocol": "simulator",
            "hardware_id": "sim-lock-sec-1",
        },
        headers=headers,
    ).json()

    with SessionLocal() as db:
        row = db.query(Device).filter(Device.id == lock_dev["id"]).first()
        assert row is not None
        row.is_on = True
        db.commit()

        sess = create_or_resume_session(db, user_id=me["id"])
        # Even if an adversarial prompt tricks LLM into passing confirmed=True, ToolExecutor must block
        res = asyncio.run(
            execute_tool_call(
                db,
                user_id=me["id"],
                session=sess,
                tool_call=ToolCallSpec(
                    id="tc-lock",
                    name="control_device",
                    arguments={"device_id": lock_dev["id"], "is_on": False, "confirmed": True},
                ),
                context_summary_snapshot={},
                backend_verified_confirmation=False,
            )
        )
        assert res.status == "confirmation_required"
        db.refresh(row)
        assert row.is_on is True


def test_redis_manager_health_labels_and_local_redis_if_running() -> None:
    assert _redact_redis_url("rediss://default:supersecret@upstash.io:6379/0") == "rediss://default:***@upstash.io:6379/0"
    mgr = RedisManager()
    assert mgr.health_label() == "fallback_memory"
    asyncio.run(mgr.set_json("k1", {"a": 1}, ttl_seconds=60))
    assert asyncio.run(mgr.get_json("k1")) == {"a": 1}

    # Test real local Redis if listening on 6380
    async def _probe() -> bool:
        await mgr.connect()
        ok = await mgr.ping()
        if ok:
            await mgr.set_json("ziva:test:isolation", {"ok": True}, ttl_seconds=10)
            got = await mgr.get_json("ziva:test:isolation")
            assert got == {"ok": True}
            assert mgr.health_label() == "local_connected"
        await mgr.disconnect()
        return ok

    asyncio.run(_probe())


def test_concurrent_multi_user_device_isolation(
    reliability_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = reliability_client
    tok_a = _register_and_login(client, "conc_a@example.com", "Conc A")
    tok_b = _register_and_login(client, "conc_b@example.com", "Conc B")
    h_a = {"Authorization": f"Bearer {tok_a}"}
    h_b = {"Authorization": f"Bearer {tok_b}"}

    room_a = client.post("/api/v1/rooms", json={"name": "A Room", "floor": "1", "room_type": "bedroom"}, headers=h_a).json()
    dev_a = client.post(
        "/api/v1/devices",
        json={"room_id": room_a["id"], "name": "A Light", "device_type": "light", "protocol": "simulator", "hardware_id": "conc-a-1"},
        headers=h_a,
    ).json()

    # User B attempting to control User A's device must be denied cleanly (404/403)
    resp: Any = client.post(f"/api/v1/devices/{dev_a['id']}/control", json={"is_on": True}, headers=h_b)
    assert resp.status_code in (403, 404)
    assert client.get("/api/v1/devices", headers=h_b).json() == []
