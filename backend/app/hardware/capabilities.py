"""Standardized Universal Device Capability Model and Identity Registry (Part 4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


class CapabilityType(StrEnum):
    """23 standardized hardware-agnostic capabilities."""

    ON_OFF = "on_off"
    BRIGHTNESS = "brightness"
    COLOR_CONTROL = "color_control"
    COLOR_TEMPERATURE = "color_temperature"
    TEMPERATURE_SENSOR = "temperature_sensor"
    HUMIDITY_SENSOR = "humidity_sensor"
    MOTION_SENSOR = "motion_sensor"
    OCCUPANCY_SENSOR = "occupancy_sensor"
    CONTACT_SENSOR = "contact_sensor"
    LOCK = "lock"
    COVER = "cover"
    FAN_CONTROL = "fan_control"
    THERMOSTAT = "thermostat"
    ENERGY_MONITORING = "energy_monitoring"
    POWER_MONITORING = "power_monitoring"
    WATER_LEAK_DETECTION = "water_leak_detection"
    SMOKE_DETECTION = "smoke_detection"
    AIR_QUALITY = "air_quality"
    CAMERA = "camera"
    MEDIA_PLAYBACK = "media_playback"
    SCENE_CONTROL = "scene_control"
    BATTERY_LEVEL = "battery_level"
    CUSTOM_CAPABILITY = "custom_capability"


@dataclass(frozen=True, slots=True)
class CapabilitySpec:
    capability: CapabilityType
    supported_commands: tuple[str, ...]
    state_keys: tuple[str, ...]
    high_risk_commands: tuple[str, ...] = ()
    description: str = ""


CAPABILITY_REGISTRY: dict[CapabilityType, CapabilitySpec] = {
    CapabilityType.ON_OFF: CapabilitySpec(
        capability=CapabilityType.ON_OFF,
        supported_commands=("turn_on", "turn_off", "toggle"),
        state_keys=("is_on",),
        description="Binary power or illumination state.",
    ),
    CapabilityType.BRIGHTNESS: CapabilitySpec(
        capability=CapabilityType.BRIGHTNESS,
        supported_commands=("set_brightness",),
        state_keys=("brightness",),
        description="Dimming level 0-100%.",
    ),
    CapabilityType.COLOR_CONTROL: CapabilitySpec(
        capability=CapabilityType.COLOR_CONTROL,
        supported_commands=("set_color",),
        state_keys=("color", "rgb", "hs"),
        description="RGB / HS color control.",
    ),
    CapabilityType.COLOR_TEMPERATURE: CapabilitySpec(
        capability=CapabilityType.COLOR_TEMPERATURE,
        supported_commands=("set_color_temperature",),
        state_keys=("color_temp_kelvin",),
        description="White spectrum color temperature in Kelvin.",
    ),
    CapabilityType.TEMPERATURE_SENSOR: CapabilitySpec(
        capability=CapabilityType.TEMPERATURE_SENSOR,
        supported_commands=("read_state",),
        state_keys=("temperature_c",),
        description="Ambient temperature measurement.",
    ),
    CapabilityType.HUMIDITY_SENSOR: CapabilitySpec(
        capability=CapabilityType.HUMIDITY_SENSOR,
        supported_commands=("read_state",),
        state_keys=("humidity_pct",),
        description="Relative humidity measurement.",
    ),
    CapabilityType.MOTION_SENSOR: CapabilitySpec(
        capability=CapabilityType.MOTION_SENSOR,
        supported_commands=("read_state",),
        state_keys=("motion_detected",),
        description="PIR / radar motion detection.",
    ),
    CapabilityType.OCCUPANCY_SENSOR: CapabilitySpec(
        capability=CapabilityType.OCCUPANCY_SENSOR,
        supported_commands=("read_state",),
        state_keys=("occupied",),
        description="Room presence / occupancy detection.",
    ),
    CapabilityType.CONTACT_SENSOR: CapabilitySpec(
        capability=CapabilityType.CONTACT_SENSOR,
        supported_commands=("read_state",),
        state_keys=("contact_open",),
        description="Door/window magnetic contact state.",
    ),
    CapabilityType.LOCK: CapabilitySpec(
        capability=CapabilityType.LOCK,
        supported_commands=("lock", "unlock"),
        state_keys=("locked",),
        high_risk_commands=("unlock",),
        description="Smart lock actuator (unlock requires explicit confirmation).",
    ),
    CapabilityType.COVER: CapabilitySpec(
        capability=CapabilityType.COVER,
        supported_commands=("open_cover", "close_cover", "stop_cover", "set_position"),
        state_keys=("position", "cover_state"),
        high_risk_commands=("open_cover",),
        description="Blinds, shades, or garage door cover.",
    ),
    CapabilityType.FAN_CONTROL: CapabilitySpec(
        capability=CapabilityType.FAN_CONTROL,
        supported_commands=("set_speed", "turn_on", "turn_off"),
        state_keys=("speed", "is_on"),
        description="Multi-speed fan controller.",
    ),
    CapabilityType.THERMOSTAT: CapabilitySpec(
        capability=CapabilityType.THERMOSTAT,
        supported_commands=("set_target_temp", "set_mode", "turn_on", "turn_off"),
        state_keys=("target_temp", "mode", "current_temp"),
        description="HVAC / thermostat setpoint and mode control.",
    ),
    CapabilityType.ENERGY_MONITORING: CapabilitySpec(
        capability=CapabilityType.ENERGY_MONITORING,
        supported_commands=("read_state",),
        state_keys=("energy_kwh",),
        description="Cumulative energy consumption in kWh.",
    ),
    CapabilityType.POWER_MONITORING: CapabilitySpec(
        capability=CapabilityType.POWER_MONITORING,
        supported_commands=("read_state",),
        state_keys=("power_watts", "voltage_v", "current_a"),
        description="Instantaneous electrical power telemetry.",
    ),
    CapabilityType.WATER_LEAK_DETECTION: CapabilitySpec(
        capability=CapabilityType.WATER_LEAK_DETECTION,
        supported_commands=("read_state",),
        state_keys=("leak_detected",),
        description="Moisture / flood hazard sensor.",
    ),
    CapabilityType.SMOKE_DETECTION: CapabilitySpec(
        capability=CapabilityType.SMOKE_DETECTION,
        supported_commands=("read_state", "silence_alarm"),
        state_keys=("smoke_detected", "co_ppm"),
        description="Smoke and carbon monoxide safety detector.",
    ),
    CapabilityType.AIR_QUALITY: CapabilitySpec(
        capability=CapabilityType.AIR_QUALITY,
        supported_commands=("read_state",),
        state_keys=("aqi", "pm25", "voc_ppb"),
        description="Indoor air quality telemetry.",
    ),
    CapabilityType.CAMERA: CapabilitySpec(
        capability=CapabilityType.CAMERA,
        supported_commands=("turn_on", "turn_off", "snapshot", "stream_status"),
        state_keys=("is_on", "recording", "motion_detected"),
        description="IP / smart camera feed and motion state.",
    ),
    CapabilityType.MEDIA_PLAYBACK: CapabilitySpec(
        capability=CapabilityType.MEDIA_PLAYBACK,
        supported_commands=("play", "pause", "stop", "set_volume"),
        state_keys=("playback_state", "volume"),
        description="Audio / media player controls.",
    ),
    CapabilityType.SCENE_CONTROL: CapabilitySpec(
        capability=CapabilityType.SCENE_CONTROL,
        supported_commands=("activate_scene",),
        state_keys=("active_scene",),
        description="Hardware scene or button controller.",
    ),
    CapabilityType.BATTERY_LEVEL: CapabilitySpec(
        capability=CapabilityType.BATTERY_LEVEL,
        supported_commands=("read_state",),
        state_keys=("battery_pct",),
        description="Battery charge percentage telemetry.",
    ),
    CapabilityType.CUSTOM_CAPABILITY: CapabilitySpec(
        capability=CapabilityType.CUSTOM_CAPABILITY,
        supported_commands=("custom_command", "read_state"),
        state_keys=("custom_state",),
        description="Generic extensible capability for unknown or custom devices.",
    ),
}

DEFAULT_CAPABILITIES_BY_TYPE: dict[str, list[str]] = {
    "light": [CapabilityType.ON_OFF, CapabilityType.BRIGHTNESS, CapabilityType.POWER_MONITORING],
    "plug": [CapabilityType.ON_OFF, CapabilityType.POWER_MONITORING, CapabilityType.ENERGY_MONITORING],
    "fan": [CapabilityType.ON_OFF, CapabilityType.FAN_CONTROL, CapabilityType.POWER_MONITORING],
    "ac": [CapabilityType.ON_OFF, CapabilityType.THERMOSTAT, CapabilityType.POWER_MONITORING],
    "thermostat": [CapabilityType.ON_OFF, CapabilityType.THERMOSTAT, CapabilityType.TEMPERATURE_SENSOR],
    "lock": [CapabilityType.LOCK, CapabilityType.BATTERY_LEVEL],
    "curtain": [CapabilityType.COVER, CapabilityType.ON_OFF],
    "camera": [CapabilityType.CAMERA, CapabilityType.MOTION_SENSOR, CapabilityType.ON_OFF],
    "alarm": [CapabilityType.ON_OFF, CapabilityType.SMOKE_DETECTION],
    "sensor": [CapabilityType.TEMPERATURE_SENSOR, CapabilityType.HUMIDITY_SENSOR, CapabilityType.BATTERY_LEVEL],
    "generic": [CapabilityType.CUSTOM_CAPABILITY],
}


def infer_capabilities(device_type: str, explicit: list[str] | None = None) -> list[str]:
    """Return validated capability strings, falling back safely to generic custom_capability."""
    raw = explicit if explicit else DEFAULT_CAPABILITIES_BY_TYPE.get(device_type.lower(), [CapabilityType.CUSTOM_CAPABILITY])
    valid: list[str] = []
    for item in raw:
        try:
            cap = CapabilityType(item)
            if cap.value not in valid:
                valid.append(cap.value)
        except ValueError:
            if CapabilityType.CUSTOM_CAPABILITY.value not in valid:
                valid.append(CapabilityType.CUSTOM_CAPABILITY.value)
    return valid or [CapabilityType.CUSTOM_CAPABILITY.value]


def supported_commands_for_capabilities(capabilities: list[str]) -> list[str]:
    cmds: list[str] = []
    for item in capabilities:
        try:
            spec = CAPABILITY_REGISTRY[CapabilityType(item)]
        except (ValueError, KeyError):
            spec = CAPABILITY_REGISTRY[CapabilityType.CUSTOM_CAPABILITY]
        for cmd in spec.supported_commands:
            if cmd not in cmds:
                cmds.append(cmd)
    return cmds


def is_high_risk_action(
    device_type: str,
    action: str,
    capabilities: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> bool:
    """Identify physical safety-critical commands requiring explicit user confirmation."""
    act = (action or "").lower().strip()
    dtype = (device_type or "").lower().strip()
    caps = capabilities or infer_capabilities(dtype)
    if dtype == "lock" and act in {"unlock", "turn_off", "disarm"}:
        return True
    if dtype == "alarm" and act in {"disarm", "turn_off"}:
        return True
    if dtype == "cover" and act in {"open_cover", "turn_on"} and (metadata or {}).get("is_garage_door"):
        return True
    for item in caps:
        try:
            spec = CAPABILITY_REGISTRY[CapabilityType(item)]
        except (ValueError, KeyError):
            continue
        if act in spec.high_risk_commands:
            return True
    return False


def validate_command_against_capabilities(
    device_type: str,
    capabilities: list[str],
    action: str,
    params: dict[str, Any] | None = None,
) -> tuple[bool, str | None]:
    """Validate that a requested command is supported by the device's declared capabilities."""
    act = (action or "").lower().strip()
    supported = set(supported_commands_for_capabilities(capabilities))
    # Map legacy generic control actions onto capability commands
    alias_map = {
        "turn_on": {"turn_on", "lock", "open_cover"},
        "turn_off": {"turn_off", "unlock", "close_cover"},
        "set_brightness": {"brightness", "set_brightness"},
        "set_speed": {"set_speed"},
        "set_target_temp": {"set_target_temp"},
        "set_state": set(supported),
    }
    if act in supported or any(c in supported for c in alias_map.get(act, set())):
        if params and "brightness" in params and CapabilityType.BRIGHTNESS.value not in capabilities:
            return False, "Device does not declare 'brightness' capability."
        if params and "speed" in params and CapabilityType.FAN_CONTROL.value not in capabilities:
            return False, "Device does not declare 'fan_control' capability."
        if params and "target_temp" in params and CapabilityType.THERMOSTAT.value not in capabilities:
            return False, "Device does not declare 'thermostat' capability."
        return True, None
    if CapabilityType.CUSTOM_CAPABILITY.value in capabilities:
        return True, None
    return (
        False,
        f"Action '{action}' is not supported by {device_type} capabilities {capabilities}.",
    )


@dataclass(slots=True)
class NormalizedDevice:
    """Universal Ziva device representation independent of manufacturer/protocol."""

    ziva_device_id: str
    native_device_id: str
    integration_id: int | None
    protocol: str
    name: str
    device_type: str
    manufacturer: str = "Generic"
    model: str = "Unknown"
    firmware_version: str = "1.0.0"
    room_id: int | None = None
    household_id: int | None = None
    owner_id: int | None = None
    connection_status: str = "online"
    last_seen: datetime | None = None
    capabilities: list[str] = field(default_factory=list)
    supported_commands: list[str] = field(default_factory=list)
    current_state: dict[str, Any] = field(default_factory=dict)
    health_status: str = "healthy"
    metadata: dict[str, Any] = field(default_factory=dict)
