"""Shared Energy Optimization and Safety Monitoring diagnostics."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Device, Room, Sensor


def compute_energy_insights(db: Session, user_id: int) -> dict[str, Any]:
    """Evaluate active load, idle devices in vacant rooms, and estimated savings."""
    rooms = list(db.scalars(select(Room).where(Room.user_id == user_id)))
    room_map = {r.id: r for r in rooms}
    room_ids = list(room_map.keys())
    devices = (
        list(db.scalars(select(Device).where(Device.room_id.in_(room_ids)))) if room_ids else []
    )

    total_watts = round(sum(d.power_watts for d in devices if d.is_online), 1)
    active_count = sum(1 for d in devices if d.is_on and d.is_online)
    recommendations: list[dict[str, Any]] = []
    potential_savings_watts = 0.0

    for dev in devices:
        room = room_map.get(dev.room_id)
        if not dev.is_on or not dev.is_online:
            continue
        if room and not room.is_occupied and dev.device_type in {"light", "ac", "fan", "plug"}:
            potential_savings_watts += dev.power_watts
            recommendations.append(
                {
                    "device_id": dev.id,
                    "device_name": dev.name,
                    "room_name": room.name,
                    "issue": "Active in vacant room",
                    "action": f"Turn off {dev.name} to save {dev.power_watts:.0f} W",
                    "savings_watts": round(dev.power_watts, 1),
                }
            )
        elif dev.device_type == "ac" and str((dev.state_payload or {}).get("mode", "")).lower() != "eco":
            eco_save = round(dev.power_watts * 0.45, 1)
            potential_savings_watts += eco_save
            recommendations.append(
                {
                    "device_id": dev.id,
                    "device_name": dev.name,
                    "room_name": room.name if room else "Home",
                    "issue": "AC running in full cooling mode",
                    "action": f"Switch {dev.name} to eco mode to save ~{eco_save:.0f} W",
                    "savings_watts": eco_save,
                }
            )

    est_daily_kwh = round((total_watts * 24.0) / 1000.0, 2)
    return {
        "agent": "EnergyOptimizationAgent",
        "total_power_watts": total_watts,
        "active_devices": active_count,
        "estimated_daily_kwh": est_daily_kwh,
        "potential_savings_watts": round(potential_savings_watts, 1),
        "recommendations": recommendations,
    }


def compute_safety_status(db: Session, user_id: int) -> dict[str, Any]:
    """Evaluate smoke/gas, high temperature, offline security devices, and lock posture."""
    rooms = list(db.scalars(select(Room).where(Room.user_id == user_id)))
    room_map = {r.id: r for r in rooms}
    room_ids = list(room_map.keys())
    devices = (
        list(db.scalars(select(Device).where(Device.room_id.in_(room_ids)))) if room_ids else []
    )
    sensors = (
        list(db.scalars(select(Sensor).where(Sensor.room_id.in_(room_ids)))) if room_ids else []
    )

    alerts: list[dict[str, Any]] = []
    status = "nominal"

    for sensor in sensors:
        room_name = room_map[sensor.room_id].name if sensor.room_id in room_map else "Home"
        if sensor.sensor_type in {"smoke", "gas"} and sensor.current_value >= 150.0:
            status = "critical"
            alerts.append(
                {
                    "severity": "critical",
                    "room": room_name,
                    "source": sensor.name,
                    "message": f"Elevated {sensor.sensor_type} reading: {sensor.current_value} {sensor.unit}",
                }
            )
        elif sensor.sensor_type == "temperature" and sensor.current_value >= 34.0:
            if status != "critical":
                status = "warning"
            alerts.append(
                {
                    "severity": "high",
                    "room": room_name,
                    "source": sensor.name,
                    "message": f"High indoor temperature detected: {sensor.current_value} °C",
                }
            )

    for dev in devices:
        room_name = room_map[dev.room_id].name if dev.room_id in room_map else "Home"
        if not dev.is_online:
            if status == "nominal":
                status = "warning"
            alerts.append(
                {
                    "severity": "medium",
                    "room": room_name,
                    "source": dev.name,
                    "message": f"Device '{dev.name}' is offline",
                }
            )
        elif dev.device_type == "lock" and not dev.is_on:
            alerts.append(
                {
                    "severity": "low",
                    "room": room_name,
                    "source": dev.name,
                    "message": f"Smart lock '{dev.name}' is currently unlocked",
                }
            )

    return {
        "agent": "SafetyMonitoringAgent",
        "overall_status": status,
        "alert_count": len(alerts),
        "alerts": alerts,
    }
