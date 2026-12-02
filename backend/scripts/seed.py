"""Idempotent development-only seed script for Ambient Home Automation Maestro."""

from __future__ import annotations

import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import AutomationRule, Device, Notification, Room, Sensor, SensorReading, User


def seed_database(db: Session) -> User:
    """Create initial development-only demo user, rooms, devices, sensors, and rules."""
    settings = get_settings()
    demo_email = os.getenv("SEED_DEMO_EMAIL", "maestro@ambient.home").strip().lower()
    demo_password = os.getenv("SEED_DEMO_PASSWORD", "").strip()

    if (
        settings.ENVIRONMENT == "production"
        and not demo_password
        and not (settings.is_vercel and settings.DATABASE_URL.startswith("sqlite:////tmp"))
    ):
        raise RuntimeError(
            "Refusing to seed default development credentials in production. "
            "Set SEED_DEMO_PASSWORD explicitly or register via /api/v1/auth/register."
        )
    if not demo_password:
        demo_password = "Maestro123!"

    user = db.scalar(select(User).where(User.email == demo_email))
    if user is None:
        user = User(
            email=demo_email,
            full_name="Kaveri Maestro",
            hashed_password=hash_password(demo_password),
            role="admin",
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    existing_rooms = list(db.scalars(select(Room).where(Room.user_id == user.id)))
    if existing_rooms:
        return user

    living = Room(
        user_id=user.id,
        name="Living Room",
        floor="Ground",
        room_type="living",
        target_temperature=22.5,
        is_occupied=True,
    )
    bedroom = Room(
        user_id=user.id,
        name="Master Bedroom",
        floor="First",
        room_type="bedroom",
        target_temperature=21.5,
        is_occupied=False,
    )
    kitchen = Room(
        user_id=user.id,
        name="Kitchen",
        floor="Ground",
        room_type="kitchen",
        target_temperature=23.0,
        is_occupied=False,
    )
    office = Room(
        user_id=user.id,
        name="Home Office",
        floor="First",
        room_type="office",
        target_temperature=22.0,
        is_occupied=True,
    )
    db.add_all([living, bedroom, kitchen, office])
    db.commit()
    for r in (living, bedroom, kitchen, office):
        db.refresh(r)

    devices = [
        Device(
            room_id=living.id,
            name="Living Ambient Light",
            device_type="light",
            protocol="mqtt",
            hardware_id="esp32-living-light",
            mqtt_topic="ambient/devices/esp32-living-light/command",
            is_online=True,
            is_on=True,
            state_payload={"brightness": 75, "color_temp": 3200},
            power_watts=10.5,
        ),
        Device(
            room_id=living.id,
            name="Living Room AC",
            device_type="ac",
            protocol="simulator",
            hardware_id="sim-living-ac",
            is_online=True,
            is_on=False,
            state_payload={"mode": "cool", "target_temp": 22},
            power_watts=0.0,
        ),
        Device(
            room_id=living.id,
            name="Living Smart Curtains",
            device_type="curtain",
            protocol="simulator",
            hardware_id="sim-living-curtains",
            is_online=True,
            is_on=True,
            state_payload={"position": 80},
            power_watts=30.0,
        ),
        Device(
            room_id=living.id,
            name="Front Door Lock",
            device_type="lock",
            protocol="simulator",
            hardware_id="sim-front-lock",
            is_online=True,
            is_on=True,
            state_payload={"locked": True},
            power_watts=4.0,
        ),
        Device(
            room_id=bedroom.id,
            name="Bedroom Ceiling Fan",
            device_type="fan",
            protocol="simulator",
            hardware_id="sim-bedroom-fan",
            is_online=True,
            is_on=False,
            state_payload={"speed": 2},
            power_watts=0.0,
        ),
        Device(
            room_id=bedroom.id,
            name="Bedroom Night Lamp",
            device_type="light",
            protocol="simulator",
            hardware_id="sim-bedroom-lamp",
            is_online=True,
            is_on=False,
            state_payload={"brightness": 40},
            power_watts=0.0,
        ),
        Device(
            room_id=kitchen.id,
            name="Kitchen Smart Plug",
            device_type="plug",
            protocol="simulator",
            hardware_id="sim-kitchen-plug",
            is_online=True,
            is_on=True,
            state_payload={"load": "coffee_maker"},
            power_watts=180.0,
        ),
        Device(
            room_id=office.id,
            name="Office Desk Light",
            device_type="light",
            protocol="simulator",
            hardware_id="sim-office-light",
            is_online=True,
            is_on=True,
            state_payload={"brightness": 90},
            power_watts=12.6,
        ),
    ]
    db.add_all(devices)
    db.commit()
    for d in devices:
        db.refresh(d)

    sensors = [
        Sensor(
            room_id=living.id,
            name="Living Room Temperature",
            sensor_type="temperature",
            unit="°C",
            hardware_id="esp32-living-temp",
            mqtt_topic="ambient/sensors/esp32-living-temp/telemetry",
            current_value=24.8,
        ),
        Sensor(
            room_id=living.id,
            name="Living Room Humidity",
            sensor_type="humidity",
            unit="%",
            hardware_id="sim-living-hum",
            current_value=52.0,
        ),
        Sensor(
            room_id=living.id,
            name="Living Ambient Lux",
            sensor_type="light_lux",
            unit="lux",
            hardware_id="esp32-living-lux",
            mqtt_topic="ambient/sensors/esp32-living-lux/telemetry",
            current_value=310.0,
        ),
        Sensor(
            room_id=living.id,
            name="Living Occupancy",
            sensor_type="occupancy",
            unit="bool",
            hardware_id="esp32-living-motion",
            mqtt_topic="ambient/sensors/esp32-living-motion/telemetry",
            current_value=1.0,
        ),
        Sensor(
            room_id=bedroom.id,
            name="Bedroom Temperature",
            sensor_type="temperature",
            unit="°C",
            hardware_id="sim-bedroom-temp",
            current_value=23.4,
        ),
        Sensor(
            room_id=bedroom.id,
            name="Bedroom Occupancy",
            sensor_type="occupancy",
            unit="bool",
            hardware_id="sim-bedroom-occ",
            current_value=0.0,
        ),
        Sensor(
            room_id=kitchen.id,
            name="Kitchen Smoke & Gas",
            sensor_type="smoke",
            unit="ppm",
            hardware_id="sim-kitchen-smoke",
            current_value=16.0,
        ),
        Sensor(
            room_id=office.id,
            name="Office Temperature",
            sensor_type="temperature",
            unit="°C",
            hardware_id="sim-office-temp",
            current_value=24.1,
        ),
        Sensor(
            room_id=living.id,
            name="Home Power Meter",
            sensor_type="power",
            unit="W",
            hardware_id="sim-home-power",
            current_value=237.1,
        ),
    ]
    db.add_all(sensors)
    db.commit()
    for s in sensors:
        db.refresh(s)
        db.add(SensorReading(sensor_id=s.id, value=s.current_value, raw_payload={"seed": True}))

    living_light = devices[0]
    living_ac = devices[1]
    bedroom_fan = devices[4]
    kitchen_plug = devices[6]

    living_temp = sensors[0]
    living_lux = sensors[2]
    living_occ = sensors[3]
    kitchen_smoke = sensors[6]

    rules = [
        AutomationRule(
            user_id=user.id,
            name="Smart Living Lighting",
            description="Turn ON Living Ambient Light when occupied and ambient light drops below 120 lux.",
            is_enabled=True,
            trigger_type="sensor",
            conditions=[
                {"kind": "room_occupancy", "room_id": living.id, "operator": "eq", "threshold": True},
                {"kind": "sensor", "sensor_id": living_lux.id, "operator": "lt", "threshold": 120},
            ],
            actions=[
                {
                    "device_id": living_light.id,
                    "is_on": True,
                    "state_payload": {"brightness": 85},
                    "notify_message": "Living Ambient Light turned on due to low ambient light.",
                }
            ],
            cooldown_seconds=30,
            priority=6,
            respect_manual_override=True,
        ),
        AutomationRule(
            user_id=user.id,
            name="High Temperature Cooling",
            description="Activate Living Room AC when Living Room temperature exceeds 28°C.",
            is_enabled=True,
            trigger_type="sensor",
            conditions=[
                {"kind": "sensor", "sensor_id": living_temp.id, "operator": "gt", "threshold": 28.0},
            ],
            actions=[
                {
                    "device_id": living_ac.id,
                    "is_on": True,
                    "state_payload": {"mode": "cool", "target_temp": 22},
                    "notify_message": "Living Room AC activated (>28°C threshold reached).",
                }
            ],
            cooldown_seconds=45,
            priority=7,
            respect_manual_override=True,
        ),
        AutomationRule(
            user_id=user.id,
            name="Energy Saving Vacant Room",
            description="Turn off Living Ambient Light when Living Room occupancy drops to 0.",
            is_enabled=True,
            trigger_type="occupancy",
            conditions=[
                {"kind": "sensor", "sensor_id": living_occ.id, "operator": "eq", "threshold": 0},
            ],
            actions=[
                {
                    "device_id": living_light.id,
                    "is_on": False,
                    "state_payload": {},
                }
            ],
            cooldown_seconds=30,
            priority=4,
            respect_manual_override=True,
        ),
        AutomationRule(
            user_id=user.id,
            name="Kitchen Smoke Safety Cutoff",
            description="Cut power to Kitchen Smart Plug and notify if smoke exceeds 150 ppm.",
            is_enabled=True,
            trigger_type="safety",
            conditions=[
                {"kind": "sensor", "sensor_id": kitchen_smoke.id, "operator": "gte", "threshold": 150},
            ],
            actions=[
                {
                    "device_id": kitchen_plug.id,
                    "is_on": False,
                    "state_payload": {},
                    "notify_message": "Safety cutoff: Kitchen Smart Plug disabled due to elevated smoke reading!",
                },
                {
                    "device_id": bedroom_fan.id,
                    "is_on": False,
                    "state_payload": {},
                },
            ],
            cooldown_seconds=15,
            priority=10,
            respect_manual_override=False,
        ),
    ]
    db.add_all(rules)
    db.add(
        Notification(
            user_id=user.id,
            title="Ambient Maestro Online",
            message="All 8 AI agents, PostgreSQL telemetry store, and IoT Simulator are ready.",
            category="system",
            severity="low",
            source_agent="SupervisorAgent",
        )
    )
    db.commit()
    return user


if __name__ == "__main__":
    with SessionLocal() as session:
        seeded = seed_database(session)
        print(f"Seeded Ambient Maestro workspace for user: {seeded.email}")
