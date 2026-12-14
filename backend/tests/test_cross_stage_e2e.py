"""Cross-stage integration tests spanning Voice, Memory, AI, Scheduler, Gateway, and Hardware."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db
from app.main import app


def test_cross_stage_voice_scheduler_memory_and_gateway_journeys(tmp_path) -> None:
    db_file = tmp_path / "test_cross_stage.db"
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
    try:
        with TestClient(app) as client:
            reg = client.post(
                "/api/v1/auth/register",
                json={"email": "cross_stage@example.com", "password": "CrossPass#2026", "full_name": "Cross QA"},
            )
            assert reg.status_code == 201
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

            room = client.post("/api/v1/rooms", headers=headers, json={"name": "Bedroom"}).json()
            light = client.post(
                "/api/v1/devices",
                headers=headers,
                json={"name": "Bedroom Light", "device_type": "light", "hardware_id": "cs-br-light", "room_id": room["id"]},
            ).json()
            assert light["is_on"] is False

            # Journey 1: Voice command -> deterministic/AI tool -> simulator state update
            v1 = client.post(
                "/api/v1/voice/chat",
                headers=headers,
                json={"text": "Hey Ziva, turn on the bedroom light", "include_tts": False},
            )
            assert v1.status_code == 200
            assert any(a["device_id"] == light["id"] and a["is_on"] is True for a in v1.json()["actions_executed"])

            # Journey 2: Scheduled action creation + due tick execution
            due_iso = (datetime.now(UTC) - timedelta(seconds=5)).isoformat()
            sched = client.post(
                "/api/v1/productivity/scheduled-actions",
                headers=headers,
                json={
                    "title": "Turn off bedroom light",
                    "device_id": light["id"],
                    "action_type": "device_control",
                    "target_payload": {"is_on": False},
                    "run_at": due_iso,
                },
            )
            assert sched.status_code in {200, 201}
            tick = client.post("/api/v1/productivity/scheduler/tick", headers=headers)
            assert tick.status_code == 200
            assert sched.json()["id"] in tick.json()["executed_ids"]

            devs = client.get("/api/v1/devices", headers=headers).json()
            assert next(d for d in devs if d["id"] == light["id"])["is_on"] is False

            # Journey 3: Cross-session memory persistence
            mem = client.post(
                "/api/v1/memories",
                headers=headers,
                json={"category": "preference", "memory_key": "sleep_temp", "content": "23C"},
            )
            assert mem.status_code in {200, 201}
            mems = client.get("/api/v1/memories", headers=headers).json()
            assert any(m["memory_key"] == "sleep_temp" and m["content"] == "23C" for m in mems)

            # Journey 4: Gateway offline queue -> reconnect flush
            import sys
            from pathlib import Path

            repo_root = str(Path(__file__).resolve().parents[2])
            if repo_root not in sys.path:
                sys.path.insert(0, repo_root)
            from gateway.ziva_gateway import ZivaIoTGateway

            gw = ZivaIoTGateway("http://localhost:8000", "tok")
            with patch("gateway.ziva_gateway.httpx.AsyncClient", side_effect=RuntimeError("internet down")):
                assert asyncio.run(gw.push_telemetry_or_queue(1, 25.4)) is False
            assert len(gw._offline_queue) == 1

            ok_resp = MagicMock()
            ok_resp.raise_for_status = MagicMock()
            mock_cli = MagicMock()
            mock_cli.__aenter__ = AsyncMock(return_value=mock_cli)
            mock_cli.__aexit__ = AsyncMock(return_value=False)
            mock_cli.post = AsyncMock(return_value=ok_resp)
            with patch("gateway.ziva_gateway.httpx.AsyncClient", return_value=mock_cli):
                flushed = asyncio.run(gw.flush_offline_queue())
            assert flushed == 1
            assert len(gw._offline_queue) == 0
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()
