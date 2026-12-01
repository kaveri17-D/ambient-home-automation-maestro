"""Shared sensor telemetry ingestion, room occupancy sync, and automation evaluation."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.redis_client import redis_manager
from app.core.ws_manager import ws_manager
from app.models import Room, Sensor, SensorReading
from app.services.automation_engine import evaluate_automations


async def ingest_sensor_reading(
    db: Session,
    sensor: Sensor,
    *,
    value: float,
    raw_payload: dict[str, Any] | None = None,
    source: str = "simulator",
    mqtt_publisher: Any | None = None,
    evaluate_rules: bool = True,
) -> SensorReading:
    """Persist sensor telemetry, update room state if occupancy, cache in Redis, broadcast WS, and evaluate rules."""
    now = datetime.now(UTC)
    rounded = round(float(value), 2)
    room = db.get(Room, sensor.room_id)

    sensor.current_value = rounded
    sensor.is_online = True
    sensor.last_reading_at = now

    if sensor.sensor_type == "occupancy" and room is not None:
        room.is_occupied = rounded >= 0.5

    reading = SensorReading(
        sensor_id=sensor.id,
        value=rounded,
        raw_payload={"source": source, **(raw_payload or {})},
        recorded_at=now,
    )
    db.add(reading)
    db.commit()
    db.refresh(reading)
    db.refresh(sensor)

    await redis_manager.set_json(
        f"sensor:{sensor.id}:latest",
        {
            "sensor_id": sensor.id,
            "room_id": sensor.room_id,
            "sensor_type": sensor.sensor_type,
            "value": rounded,
            "unit": sensor.unit,
            "recorded_at": now.isoformat(),
        },
        ttl_seconds=300,
    )

    if room is not None:
        await ws_manager.broadcast(
            "sensor_reading",
            {
                "sensor_id": sensor.id,
                "room_id": sensor.room_id,
                "name": sensor.name,
                "sensor_type": sensor.sensor_type,
                "unit": sensor.unit,
                "value": rounded,
                "source": source,
                "recorded_at": now.isoformat(),
            },
            user_id=room.user_id,
        )

    if evaluate_rules and room is not None:
        await evaluate_automations(
            db,
            user_id=room.user_id,
            trigger_context={
                "trigger": "sensor_reading",
                "sensor_id": sensor.id,
                "sensor_type": sensor.sensor_type,
                "room_id": sensor.room_id,
                "value": rounded,
                "source": source,
            },
            mqtt_publisher=mqtt_publisher,
        )

    return reading
