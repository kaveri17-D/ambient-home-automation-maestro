"""Comprehensive completion tests for Memory, Calendar, Scheduler, Households, and Safety."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

os.environ["ENVIRONMENT"] = "development"
os.environ["MQTT_ENABLED"] = "false"
os.environ["SIMULATOR_ENABLED_ON_STARTUP"] = "false"
os.environ["GEMINI_API_KEY"] = ""

from app.ai.context_manager import build_session_memory_bundle, load_privacy_safe_home_snapshot  # noqa: E402
from app.ai.schemas import ToolCallSpec  # noqa: E402
from app.ai.tool_executor import execute_tool_call  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Device, Notification, ScheduledAction, ZivaTimer  # noqa: E402
from app.services.scheduler_service import process_due_scheduled_actions, process_due_timers  # noqa: E402
from app.voice.voice_session import create_or_resume_session  # noqa: E402
from scripts.seed import seed_database  # noqa: E402


@pytest.fixture()
def comp_db(tmp_path: Path) -> Generator[Session, None, None]:
    db_file = tmp_path / "test_completion.db"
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
    with TestingSession() as session:
        seed_database(session)
        yield session

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def comp_client(comp_db: Session) -> Generator[TestClient, None, None]:
    with TestClient(app) as client:
        yield client


def _register_and_login(client: TestClient, email: str, name: str) -> tuple[str, int]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": name, "password": "Password123!"},
    )
    assert reg.status_code == 201, reg.text
    body = reg.json()
    return body["access_token"], body["user"]["id"]


def test_persistent_memory_crud_tool_injection_and_isolation(
    comp_client: TestClient, comp_db: Session
) -> None:
    login_a = comp_client.post(
        "/api/v1/auth/login",
        json={"email": "maestro@ambient.home", "password": "Maestro123!"},
    )
    assert login_a.status_code == 200
    token_a = login_a.json()["access_token"]
    user_a_id = login_a.json()["user"]["id"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    token_b, user_b_id = _register_and_login(comp_client, "mem_user_b@ambient.home", "User B")
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Save + upsert memory via REST
    m1 = comp_client.post(
        "/api/v1/memories",
        json={
            "category": "preference",
            "memory_key": "bedroom_fan_speed",
            "content": "Prefer bedroom fan at speed 2",
        },
        headers=headers_a,
    )
    assert m1.status_code == 201
    mem_id = m1.json()["id"]

    # Upsert same key updates without creating duplicate
    m2 = comp_client.post(
        "/api/v1/memories",
        json={
            "category": "preference",
            "memory_key": "Bedroom Fan Speed",
            "content": "Prefer bedroom fan at speed 2 at night",
        },
        headers=headers_a,
    )
    assert m2.status_code == 201
    assert m2.json()["id"] == mem_id
    assert len(comp_client.get("/api/v1/memories", headers=headers_a).json()) == 1

    # Context injection retrieves relevant memory for "Set my usual fan setting"
    session_a = create_or_resume_session(comp_db, user_id=user_a_id)
    _, _, _, snap_a = load_privacy_safe_home_snapshot(comp_db, user_id=user_a_id)
    bundle_a = build_session_memory_bundle(
        comp_db,
        user_id=user_a_id,
        session=session_a,
        normalized_utterance="Set my usual fan setting",
        rooms_snap=snap_a["rooms"],
    )
    assert any(m["memory_key"] == "bedroom_fan_speed" for m in bundle_a["durable_memories"])

    # Strict cross-user isolation: User B sees zero memories and cannot mutate/delete User A's memory
    assert comp_client.get("/api/v1/memories", headers=headers_b).json() == []
    assert (
        comp_client.patch(
            f"/api/v1/memories/{mem_id}", json={"content": "Hijacked"}, headers=headers_b
        ).status_code
        == 404
    )
    assert comp_client.delete(f"/api/v1/memories/{mem_id}", headers=headers_b).status_code == 404

    session_b = create_or_resume_session(comp_db, user_id=user_b_id)
    _, _, _, snap_b = load_privacy_safe_home_snapshot(comp_db, user_id=user_b_id)
    bundle_b = build_session_memory_bundle(
        comp_db,
        user_id=user_b_id,
        session=session_b,
        normalized_utterance="bedroom fan speed",
        rooms_snap=snap_b["rooms"],
    )
    assert bundle_b["durable_memories"] == []

    # AI tools save_memory / get_memories / update_memory / delete_memory work cleanly
    res_save = asyncio.run(
        execute_tool_call(
            comp_db,
            user_id=user_a_id,
            session=session_a,
            tool_call=ToolCallSpec(
                id="tc_mem_1",
                name="save_memory",
                arguments={
                    "category": "fact",
                    "memory_key": "dog_name",
                    "content": "My dog's name is Bruno",
                },
            ),
            context_summary_snapshot={},
        )
    )
    assert res_save.status == "ok"
    dog_id = res_save.data["memory"]["id"]

    res_del = asyncio.run(
        execute_tool_call(
            comp_db,
            user_id=user_a_id,
            session=session_a,
            tool_call=ToolCallSpec(id="tc_mem_2", name="delete_memory", arguments={"memory_id": dog_id}),
            context_summary_snapshot={},
        )
    )
    assert res_del.status == "ok"


def test_calendar_conflicts_and_scheduled_actions_execution_and_failure_recovery(
    comp_client: TestClient, comp_db: Session
) -> None:
    login = comp_client.post(
        "/api/v1/auth/login",
        json={"email": "maestro@ambient.home", "password": "Maestro123!"},
    )
    token = login.json()["access_token"]
    user_id = login.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {token}"}

    t_start = datetime.now(UTC) + timedelta(hours=2)
    ev1 = comp_client.post(
        "/api/v1/productivity/calendar",
        json={"title": "Electrician visit", "start_at": t_start.isoformat(), "location": "Home"},
        headers=headers,
    )
    assert ev1.status_code == 201
    assert ev1.json()["conflicts"] == []

    # Overlapping event flags conflict
    ev2 = comp_client.post(
        "/api/v1/productivity/calendar",
        json={"title": "Team Sync", "start_at": (t_start + timedelta(minutes=20)).isoformat()},
        headers=headers,
    )
    assert ev2.status_code == 201
    assert len(ev2.json()["conflicts"]) == 1
    assert ev2.json()["conflicts"][0]["title"] == "Electrician visit"

    # Sensitive lock unlock scheduling MUST be blocked without explicit confirmation
    lock_dev = comp_db.scalar(select(Device).where(Device.device_type == "lock"))
    assert lock_dev is not None
    bad_sched = comp_client.post(
        "/api/v1/productivity/scheduled-actions",
        json={
            "device_id": lock_dev.id,
            "title": "Unlock front door later",
            "target_payload": {"is_on": False},
            "delay_minutes": 10,
            "confirmed": False,
        },
        headers=headers,
    )
    assert bad_sched.status_code == 403

    # Schedule light OFF in past due window -> executes cleanly via scheduler tick
    light = comp_db.scalar(select(Device).where(Device.device_type == "light"))
    assert light is not None
    light.is_on = True
    comp_db.commit()

    past_due = datetime.now(UTC) - timedelta(minutes=1)
    sched_ok = comp_client.post(
        "/api/v1/productivity/scheduled-actions",
        json={
            "device_id": light.id,
            "title": "Turn off living light",
            "target_payload": {"is_on": False},
            "run_at": past_due.isoformat(),
            "recurrence": "daily",
        },
        headers=headers,
    )
    assert sched_ok.status_code == 201
    sched_id = sched_ok.json()["id"]

    # Add an expired timer too
    expired_timer = ZivaTimer(
        user_id=user_id,
        label="Boil Water",
        duration_seconds=30,
        ends_at=datetime.now(UTC) - timedelta(seconds=5),
        status="running",
    )
    comp_db.add(expired_timer)
    comp_db.commit()

    res_tick = asyncio.run(process_due_scheduled_actions(comp_db, user_id=user_id))
    timer_tick = asyncio.run(process_due_timers(comp_db, user_id=user_id))
    assert sched_id in res_tick["executed_ids"]
    assert expired_timer.id in timer_tick

    comp_db.refresh(light)
    assert light.is_on is False
    # Daily recurrence created next pending action
    pending_next = list(
        comp_db.scalars(
            select(ScheduledAction).where(
                ScheduledAction.user_id == user_id, ScheduledAction.status == "pending"
            )
        )
    )
    assert len(pending_next) == 1

    # Failure recovery: offline device fails truthfully and logs warning notification
    light.is_online = False
    comp_db.commit()
    sched_fail = comp_client.post(
        "/api/v1/productivity/scheduled-actions",
        json={
            "device_id": light.id,
            "title": "Should fail offline",
            "target_payload": {"is_on": True},
            "run_at": (datetime.now(UTC) - timedelta(seconds=5)).isoformat(),
        },
        headers=headers,
    )
    assert sched_fail.status_code == 201
    fail_id = sched_fail.json()["id"]
    fail_tick = asyncio.run(process_due_scheduled_actions(comp_db, user_id=user_id))
    assert fail_id in fail_tick["failed_ids"]
    failed_row = comp_db.get(ScheduledAction, fail_id)
    assert failed_row is not None and failed_row.status == "failed"
    assert "offline" in (failed_row.last_error or "").lower()
    notifs = list(comp_db.scalars(select(Notification).where(Notification.user_id == user_id)))
    assert any("failed" in n.title.lower() for n in notifs)


def test_household_roles_shared_rooms_and_guest_isolation(
    comp_client: TestClient, comp_db: Session
) -> None:
    login_a = comp_client.post(
        "/api/v1/auth/login",
        json={"email": "maestro@ambient.home", "password": "Maestro123!"},
    )
    token_a = login_a.json()["access_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    token_member, _ = _register_and_login(comp_client, "hh_member@ambient.home", "Member User")
    token_guest, guest_id = _register_and_login(comp_client, "hh_guest@ambient.home", "Guest User")
    token_outsider, _ = _register_and_login(comp_client, "hh_outsider@ambient.home", "Outsider")
    headers_m = {"Authorization": f"Bearer {token_member}"}
    headers_g = {"Authorization": f"Bearer {token_guest}"}
    headers_o = {"Authorization": f"Bearer {token_outsider}"}

    # User A creates household, adds member + guest, shares room 1
    hh = comp_client.post("/api/v1/households", json={"name": "Deshmukh Home"}, headers=headers_a)
    assert hh.status_code == 201
    hh_id = hh.json()["id"]

    assert (
        comp_client.post(
            f"/api/v1/households/{hh_id}/members",
            json={"email": "hh_member@ambient.home", "role": "member"},
            headers=headers_a,
        ).status_code
        == 201
    )
    assert (
        comp_client.post(
            f"/api/v1/households/{hh_id}/members",
            json={"email": "hh_guest@ambient.home", "role": "guest"},
            headers=headers_a,
        ).status_code
        == 201
    )

    rooms_a = comp_client.get("/api/v1/rooms", headers=headers_a).json()
    shared_room_id = rooms_a[0]["id"]
    unshared_room_id = rooms_a[1]["id"]
    assert (
        comp_client.post(
            f"/api/v1/households/{hh_id}/rooms/{shared_room_id}", headers=headers_a
        ).status_code
        == 200
    )

    # Member sees ONLY shared room (not unshared room!) and CAN control its devices
    m_rooms = comp_client.get("/api/v1/rooms", headers=headers_m).json()
    assert [r["id"] for r in m_rooms] == [shared_room_id]
    m_devices = comp_client.get(f"/api/v1/devices?room_id={shared_room_id}", headers=headers_m).json()
    assert len(m_devices) >= 1
    shared_dev_id = m_devices[0]["id"]
    assert (
        comp_client.post(
            f"/api/v1/devices/{shared_dev_id}/control",
            json={"is_on": True},
            headers=headers_m,
        ).status_code
        == 200
    )

    # Guest can READ shared room/devices, but CANNOT control via REST or AI tool
    assert len(comp_client.get("/api/v1/rooms", headers=headers_g).json()) == 1
    assert (
        comp_client.post(
            f"/api/v1/devices/{shared_dev_id}/control",
            json={"is_on": False},
            headers=headers_g,
        ).status_code
        == 404
    )
    guest_sess = create_or_resume_session(comp_db, user_id=guest_id)
    guest_tool = asyncio.run(
        execute_tool_call(
            comp_db,
            user_id=guest_id,
            session=guest_sess,
            tool_call=ToolCallSpec(
                id="tc_guest_block",
                name="control_device",
                arguments={"device_id": shared_dev_id, "is_on": False},
            ),
            context_summary_snapshot={},
        )
    )
    assert guest_tool.status == "blocked"

    # Outsider cannot see household or shared room or unshared room
    assert comp_client.get("/api/v1/households", headers=headers_o).json() == []
    assert comp_client.get("/api/v1/rooms", headers=headers_o).json() == []
    assert (
        comp_client.get(f"/api/v1/devices?room_id={unshared_room_id}", headers=headers_o).status_code
        == 404
    )
