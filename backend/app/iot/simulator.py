"""Modular IoT Simulator with per-user isolation producing realistic telemetry and events."""

from __future__ import annotations

import asyncio
import logging
import math
import random
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.ws_manager import ws_manager
from app.models import Device, Room, Sensor
from app.services.notification_service import create_notification
from app.services.sensor_service import ingest_sensor_reading

logger = logging.getLogger("ambient.simulator")


class IoTSimulator:
    """Standalone, toggleable IoT simulator scoped per authenticated user."""

    def __init__(self) -> None:
        self._default_enabled: bool = False
        self._user_enabled: dict[int, bool] = {}
        self._user_tick_counts: dict[int, int] = {}
        self._tick_seconds: float = get_settings().SIMULATOR_TICK_SECONDS
        self._task: asyncio.Task[None] | None = None
        self._tick_count: int = 0
        self._last_tick_at: datetime | None = None
        # Maps sensor_id -> (owner_user_id, override_value)
        self._manual_overrides: dict[int, tuple[int, float]] = {}

    @property
    def is_enabled(self) -> bool:
        return self._default_enabled or any(self._user_enabled.values())

    def is_enabled_for_user(self, user_id: int) -> bool:
        return self._user_enabled.get(user_id, self._default_enabled)

    def get_status(self, user_id: int | None = None) -> dict[str, Any]:
        if user_id is None:
            return {
                "enabled": self.is_enabled,
                "tick_seconds": self._tick_seconds,
                "tick_count": self._tick_count,
                "last_tick_at": self._last_tick_at.isoformat() if self._last_tick_at else None,
                "active_overrides": {sid: val for sid, (_, val) in self._manual_overrides.items()},
            }
        return {
            "enabled": self.is_enabled_for_user(user_id),
            "tick_seconds": self._tick_seconds,
            "tick_count": self._user_tick_counts.get(user_id, 0),
            "last_tick_at": self._last_tick_at.isoformat() if self._last_tick_at else None,
            "active_overrides": {
                sid: val for sid, (uid, val) in self._manual_overrides.items() if uid == user_id
            },
        }

    def _ensure_loop(self) -> None:
        if self.is_enabled and (self._task is None or self._task.done()):
            self._task = asyncio.create_task(self._run_loop(), name="iot-simulator-loop")

    async def start(self, enabled: bool | None = None) -> None:
        if enabled is None:
            enabled = get_settings().SIMULATOR_ENABLED_ON_STARTUP
        self._default_enabled = enabled
        self._ensure_loop()

    async def stop(self) -> None:
        self._default_enabled = False
        self._user_enabled.clear()
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    async def toggle(
        self, enabled: bool, *, user_id: int, tick_seconds: float | None = None
    ) -> dict[str, Any]:
        if tick_seconds is not None:
            self._tick_seconds = max(1.0, min(60.0, float(tick_seconds)))
        self._user_enabled[user_id] = enabled
        if enabled:
            self._ensure_loop()
        status_payload = self.get_status(user_id=user_id)
        await ws_manager.broadcast("simulator_status", status_payload, user_id=user_id)
        return status_payload

    async def set_sensor_override(
        self, db: Session, sensor_id: int, value: float, *, user_id: int
    ) -> Sensor | None:
        sensor = db.get(Sensor, sensor_id)
        if sensor is None:
            return None
        self._manual_overrides[sensor_id] = (user_id, float(value))
        await ingest_sensor_reading(
            db,
            sensor,
            value=value,
            raw_payload={"override": True},
            source="simulator_override",
        )
        await ws_manager.broadcast(
            "simulator_status", self.get_status(user_id=user_id), user_id=user_id
        )
        return sensor

    async def clear_sensor_overrides(
        self, *, user_id: int, sensor_id: int | None = None
    ) -> dict[str, Any]:
        """Clear one or all manual simulator overrides scoped to user_id."""
        if sensor_id is not None:
            entry = self._manual_overrides.get(sensor_id)
            if entry is not None and entry[0] == user_id:
                self._manual_overrides.pop(sensor_id, None)
        else:
            for sid, entry in list(self._manual_overrides.items()):
                if entry[0] == user_id:
                    self._manual_overrides.pop(sid, None)
        status_payload = self.get_status(user_id=user_id)
        await ws_manager.broadcast("simulator_status", status_payload, user_id=user_id)
        return status_payload

    async def set_device_connectivity(
        self, db: Session, device_id: int, is_online: bool
    ) -> Device | None:
        device = db.get(Device, device_id)
        if device is None:
            return None
        device.is_online = is_online
        device.last_seen_at = datetime.now(UTC)
        db.commit()
        db.refresh(device)

        room = db.get(Room, device.room_id)
        if room is not None:
            await ws_manager.broadcast(
                "device_state",
                {
                    "id": device.id,
                    "room_id": device.room_id,
                    "name": device.name,
                    "device_type": device.device_type,
                    "is_online": device.is_online,
                    "is_on": device.is_on,
                    "state_payload": device.state_payload,
                    "power_watts": device.power_watts,
                    "source": "simulator_connectivity",
                    "last_seen_at": device.last_seen_at.isoformat(),
                },
                user_id=room.user_id,
            )
        return device

    async def trigger_event(
        self, db: Session, room_id: int, event_kind: str
    ) -> dict[str, Any]:
        room = db.get(Room, room_id)
        if room is None:
            raise ValueError("Room not found")

        sensors = list(db.scalars(select(Sensor).where(Sensor.room_id == room_id)))
        by_type = {s.sensor_type: s for s in sensors}
        updated: list[dict[str, Any]] = []

        if event_kind == "motion_detected":
            for stype in ("motion", "occupancy"):
                if stype in by_type:
                    self._manual_overrides.pop(by_type[stype].id, None)
                    await ingest_sensor_reading(db, by_type[stype], value=1.0, source="simulator_event")
                    updated.append({"sensor_id": by_type[stype].id, "value": 1.0})
        elif event_kind == "room_vacant":
            for stype in ("motion", "occupancy"):
                if stype in by_type:
                    self._manual_overrides.pop(by_type[stype].id, None)
                    await ingest_sensor_reading(db, by_type[stype], value=0.0, source="simulator_event")
                    updated.append({"sensor_id": by_type[stype].id, "value": 0.0})
        elif event_kind == "high_temp":
            if "temperature" in by_type:
                val = 30.5
                self._manual_overrides[by_type["temperature"].id] = (room.user_id, val)
                await ingest_sensor_reading(db, by_type["temperature"], value=val, source="simulator_event")
                updated.append({"sensor_id": by_type["temperature"].id, "value": val})
        elif event_kind == "dark_room":
            if "light_lux" in by_type:
                val = 35.0
                self._manual_overrides[by_type["light_lux"].id] = (room.user_id, val)
                await ingest_sensor_reading(db, by_type["light_lux"], value=val, source="simulator_event")
                updated.append({"sensor_id": by_type["light_lux"].id, "value": val})
        elif event_kind == "smoke_alert":
            smoke_sensor = by_type.get("smoke") or by_type.get("gas")
            if smoke_sensor:
                val = 420.0
                self._manual_overrides[smoke_sensor.id] = (room.user_id, val)
                await ingest_sensor_reading(db, smoke_sensor, value=val, source="simulator_event")
                updated.append({"sensor_id": smoke_sensor.id, "value": val})
            await create_notification(
                db,
                user_id=room.user_id,
                title=f"Safety Alert in {room.name}",
                message="Simulated smoke/air-quality spike detected (420 ppm). Safety Monitoring Agent notified.",
                category="safety",
                severity="critical",
                source_agent="SafetyMonitoringAgent",
            )

        return {"room_id": room_id, "event_kind": event_kind, "updated_sensors": updated}

    async def _run_loop(self) -> None:
        logger.info("IoT Simulator loop started (interval=%.1fs)", self._tick_seconds)
        while self.is_enabled:
            try:
                await self.step_once()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.exception("IoT Simulator tick failed: %s", exc)
            await asyncio.sleep(self._tick_seconds)

    async def step_once(
        self, *, only_user_id: int | None = None, db: Session | None = None
    ) -> None:
        """Execute a realistic telemetry pass across enabled users' sensors."""
        self._tick_count += 1
        now = datetime.now(UTC)
        self._last_tick_at = now
        phase = (now.minute * 60 + now.second) / 3600.0 * 2.0 * math.pi

        owns_session = db is None
        session = SessionLocal() if owns_session else db
        try:
            sensors = list(session.scalars(select(Sensor).where(Sensor.is_online.is_(True))))
            rooms = {r.id: r for r in session.scalars(select(Room))}
            devices_by_room: dict[int, list[Device]] = {}
            for dev in session.scalars(select(Device)):
                devices_by_room.setdefault(dev.room_id, []).append(dev)

            ticked_users: set[int] = set()
            for sensor in sensors:
                room = rooms.get(sensor.room_id)
                if room is None:
                    continue
                if only_user_id is not None and room.user_id != only_user_id:
                    continue
                if not self.is_enabled_for_user(room.user_id):
                    continue

                ticked_users.add(room.user_id)
                if sensor.id in self._manual_overrides:
                    next_val = self._manual_overrides[sensor.id][1]
                else:
                    room_devices = devices_by_room.get(sensor.room_id, [])
                    next_val = self._compute_next_value(sensor, room, room_devices, phase)

                await ingest_sensor_reading(
                    session,
                    sensor,
                    value=next_val,
                    raw_payload={"tick": self._tick_count},
                    source="simulator",
                )

            for uid in ticked_users:
                self._user_tick_counts[uid] = self._user_tick_counts.get(uid, 0) + 1
        finally:
            if owns_session:
                session.close()

    def _compute_next_value(
        self,
        sensor: Sensor,
        room: Room | None,
        room_devices: list[Device],
        phase: float,
    ) -> float:
        cur = float(sensor.current_value)
        stype = sensor.sensor_type
        ac_on = any(d.device_type in {"ac", "thermostat"} and d.is_on for d in room_devices)
        light_on = any(d.device_type == "light" and d.is_on for d in room_devices)

        if stype == "temperature":
            target = (room.target_temperature if room else 22.5) if ac_on else 25.5 + 1.8 * math.sin(phase)
            drift = (target - cur) * 0.12 + random.uniform(-0.18, 0.18)
            return max(15.0, min(38.0, cur + drift))

        if stype == "humidity":
            target = 44.0 if ac_on else 54.0 + 4.0 * math.cos(phase)
            drift = (target - cur) * 0.1 + random.uniform(-0.6, 0.6)
            return max(20.0, min(85.0, cur + drift))

        if stype == "light_lux":
            base_lux = 460.0 if light_on else 140.0 + 80.0 * math.sin(phase)
            drift = (base_lux - cur) * 0.25 + random.uniform(-8.0, 8.0)
            return max(5.0, min(1000.0, cur + drift))

        if stype == "power":
            total_watts = sum(d.power_watts for d in room_devices if d.is_online)
            return max(0.0, total_watts + random.uniform(-4.0, 4.0))

        if stype in {"occupancy", "motion"}:
            if cur >= 0.5:
                return 1.0 if random.random() > 0.04 else 0.0
            return 0.0

        if stype in {"smoke", "gas"}:
            return max(5.0, min(40.0, 18.0 + random.uniform(-3.0, 3.0)))

        return cur + random.uniform(-0.5, 0.5)


iot_simulator = IoTSimulator()
