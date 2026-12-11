"""Shared device control, power estimation, MQTT dispatch, and event logging service."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.redis_client import redis_manager
from app.core.ws_manager import ws_manager
from app.models import Device, DeviceEvent, Room

DEVICE_BASE_WATTS: dict[str, float] = {
    "light": 14.0,
    "ac": 1450.0,
    "fan": 60.0,
    "lock": 4.0,
    "camera": 9.0,
    "plug": 180.0,
    "curtain": 30.0,
    "thermostat": 5.0,
    "alarm": 18.0,
}


def estimate_power_watts(device_type: str, is_on: bool, state_payload: dict[str, Any]) -> float:
    """Compute realistic device wattage from device type and current state payload."""
    if not is_on:
        return 1.5 if device_type in {"camera", "thermostat", "lock"} else 0.0
    base = DEVICE_BASE_WATTS.get(device_type, 25.0)
    if device_type == "light":
        try:
            brightness = float(state_payload.get("brightness", 100))
        except (TypeError, ValueError):
            brightness = 100.0
        return round(base * max(0.1, min(1.0, brightness / 100.0)), 1)
    if device_type == "fan":
        try:
            speed = float(state_payload.get("speed", 2))
        except (TypeError, ValueError):
            speed = 2.0
        return round(base * max(0.3, min(1.0, speed / 3.0)), 1)
    if device_type == "ac":
        mode = str(state_payload.get("mode", "cool")).lower()
        return round(base * (0.55 if mode == "eco" else 1.0), 1)
    return base


async def control_device(
    db: Session,
    device: Device,
    *,
    is_on: bool | None = None,
    state_payload: dict[str, Any] | None = None,
    source: str = "user",
    manual_override_minutes: int = 15,
    mqtt_publisher: Any | None = None,
) -> Device:
    """Apply a validated state transition to a device, persist event, publish MQTT, and broadcast WS."""
    previous_state = {
        "is_on": device.is_on,
        "state_payload": dict(device.state_payload or {}),
        "power_watts": device.power_watts,
    }

    next_is_on = device.is_on if is_on is None else is_on
    merged_payload = dict(device.state_payload or {})
    if state_payload:
        merged_payload.update(state_payload)
    if device.device_type == "lock":
        merged_payload["locked"] = bool(next_is_on)

    now = datetime.now(UTC)
    device.is_on = next_is_on
    device.state_payload = merged_payload
    device.power_watts = estimate_power_watts(device.device_type, next_is_on, merged_payload)
    device.last_seen_at = now
    if source in {"user", "voice_assistant"} and manual_override_minutes > 0:
        device.manual_override_until = now + timedelta(minutes=manual_override_minutes)
    elif source in {"user", "voice_assistant"} and manual_override_minutes == 0:
        device.manual_override_until = None

    new_state = {
        "is_on": device.is_on,
        "state_payload": dict(device.state_payload),
        "power_watts": device.power_watts,
    }

    event = DeviceEvent(
        device_id=device.id,
        event_type="state_changed" if previous_state["is_on"] != device.is_on else "updated",
        source=source,
        previous_state=previous_state,
        new_state=new_state,
    )
    db.add(event)
    db.commit()
    db.refresh(device)

    await redis_manager.set_json(
        f"device:{device.id}:state",
        {"id": device.id, "is_on": device.is_on, "state_payload": device.state_payload},
        ttl_seconds=300,
    )

    if mqtt_publisher is not None and device.protocol == "mqtt":
        await mqtt_publisher.publish_device_command(device)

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
                "source": source,
                "last_seen_at": device.last_seen_at.isoformat(),
            },
            user_id=room.user_id,
        )
    return device
