"""Pydantic request and response schemas for Ambient Home Automation Maestro."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

# ------------------------------------------------------------------------------
# Auth & User Schemas
# ------------------------------------------------------------------------------


class UserRegister(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=6, max_length=128)


class UserLogin(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: str
    role: str
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserRead


# ------------------------------------------------------------------------------
# Room Schemas
# ------------------------------------------------------------------------------


class RoomCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    floor: str = Field(default="Ground", max_length=50)
    room_type: str = Field(default="living", max_length=50)
    target_temperature: float = Field(default=22.5, ge=10.0, le=35.0)
    is_occupied: bool = False


class RoomUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    floor: str | None = Field(default=None, max_length=50)
    room_type: str | None = Field(default=None, max_length=50)
    target_temperature: float | None = Field(default=None, ge=10.0, le=35.0)
    is_occupied: bool | None = None


class RoomRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    name: str
    floor: str
    room_type: str
    target_temperature: float
    is_occupied: bool
    created_at: datetime


# ------------------------------------------------------------------------------
# Device Schemas
# ------------------------------------------------------------------------------

DeviceType = Literal[
    "light", "ac", "fan", "lock", "camera", "plug", "curtain", "thermostat", "alarm"
]
DeviceProtocol = Literal["mqtt", "http", "simulator"]


class DeviceCreate(BaseModel):
    room_id: int
    name: str = Field(min_length=1, max_length=120)
    device_type: DeviceType
    protocol: DeviceProtocol = "simulator"
    hardware_id: str = Field(min_length=2, max_length=100)
    mqtt_topic: str | None = None
    is_on: bool = False
    state_payload: dict[str, Any] = Field(default_factory=dict)
    power_watts: float = Field(default=0.0, ge=0.0, le=10000.0)


class DeviceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    room_id: int | None = None
    protocol: DeviceProtocol | None = None
    mqtt_topic: str | None = None
    is_online: bool | None = None


class DeviceControlRequest(BaseModel):
    is_on: bool | None = None
    state_payload: dict[str, Any] | None = None
    manual_override_minutes: int = Field(default=15, ge=0, le=1440)


class DeviceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    room_id: int
    name: str
    device_type: str
    protocol: str
    hardware_id: str
    mqtt_topic: str | None
    is_online: bool
    is_on: bool
    state_payload: dict[str, Any]
    power_watts: float
    manual_override_until: datetime | None
    last_seen_at: datetime
    created_at: datetime
    updated_at: datetime


class DeviceEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: int
    event_type: str
    source: str
    previous_state: dict[str, Any]
    new_state: dict[str, Any]
    created_at: datetime


# ------------------------------------------------------------------------------
# Sensor Schemas
# ------------------------------------------------------------------------------

SensorType = Literal[
    "temperature",
    "humidity",
    "light_lux",
    "occupancy",
    "motion",
    "smoke",
    "gas",
    "power",
]


class SensorCreate(BaseModel):
    room_id: int
    device_id: int | None = None
    name: str = Field(min_length=1, max_length=120)
    sensor_type: SensorType
    unit: str = Field(default="", max_length=24)
    hardware_id: str = Field(min_length=2, max_length=100)
    mqtt_topic: str | None = None
    current_value: float = 0.0


class SensorReadingCreate(BaseModel):
    value: float
    raw_payload: dict[str, Any] = Field(default_factory=dict)


class SensorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    room_id: int
    device_id: int | None
    name: str
    sensor_type: str
    unit: str
    hardware_id: str
    mqtt_topic: str | None
    current_value: float
    is_online: bool
    last_reading_at: datetime
    created_at: datetime


class SensorReadingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sensor_id: int
    value: float
    raw_payload: dict[str, Any]
    recorded_at: datetime


# ------------------------------------------------------------------------------
# Automation Rule Schemas
# ------------------------------------------------------------------------------

ConditionOperator = Literal["gt", "gte", "lt", "lte", "eq", "neq"]


class AutomationCondition(BaseModel):
    kind: Literal["sensor", "room_occupancy", "device_state", "time_range"] = "sensor"
    sensor_id: int | None = None
    sensor_type: str | None = None
    room_id: int | None = None
    device_id: int | None = None
    operator: ConditionOperator = "gt"
    threshold: float | bool | str | None = None
    start_hour: int | None = Field(default=None, ge=0, le=23)
    end_hour: int | None = Field(default=None, ge=0, le=23)


class AutomationAction(BaseModel):
    device_id: int
    is_on: bool
    state_payload: dict[str, Any] = Field(default_factory=dict)
    notify_message: str | None = None


class AutomationRuleCreate(BaseModel):
    name: str = Field(min_length=2, max_length=140)
    description: str = Field(default="", max_length=500)
    is_enabled: bool = True
    trigger_type: Literal["sensor", "time", "occupancy", "device_state", "safety"] = "sensor"
    conditions: list[AutomationCondition] = Field(min_length=1)
    actions: list[AutomationAction] = Field(min_length=1)
    cooldown_seconds: int = Field(default=60, ge=0, le=86400)
    priority: int = Field(default=5, ge=1, le=10)
    respect_manual_override: bool = True


class AutomationRuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=140)
    description: str | None = Field(default=None, max_length=500)
    is_enabled: bool | None = None
    trigger_type: Literal["sensor", "time", "occupancy", "device_state", "safety"] | None = None
    conditions: list[AutomationCondition] | None = None
    actions: list[AutomationAction] | None = None
    cooldown_seconds: int | None = Field(default=None, ge=0, le=86400)
    priority: int | None = Field(default=None, ge=1, le=10)
    respect_manual_override: bool | None = None


class AutomationRuleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    name: str
    description: str
    is_enabled: bool
    trigger_type: str
    conditions: list[dict[str, Any]]
    actions: list[dict[str, Any]]
    cooldown_seconds: int
    priority: int
    respect_manual_override: bool
    last_triggered_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AutomationExecutionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rule_id: int
    status: str
    trigger_context: dict[str, Any]
    actions_taken: list[dict[str, Any]]
    error_message: str | None
    executed_at: datetime


# ------------------------------------------------------------------------------
# Notification & AI Maestro Schemas
# ------------------------------------------------------------------------------


class NotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    category: str
    severity: str
    title: str
    message: str
    is_read: bool
    source_agent: str
    created_at: datetime


class AICommandRequest(BaseModel):
    command: str = Field(min_length=1, max_length=1000)
    input_mode: Literal["text", "voice"] = "text"


class AICommandResponse(BaseModel):
    id: int
    command_text: str
    input_mode: str
    intent: str
    agents_invoked: list[str]
    plan_summary: str
    response_text: str
    actions_executed: list[dict[str, Any]]
    used_llm: bool
    latency_ms: int
    created_at: datetime


# ------------------------------------------------------------------------------
# Simulator Control Schemas
# ------------------------------------------------------------------------------


class SimulatorToggleRequest(BaseModel):
    enabled: bool
    tick_seconds: float | None = Field(default=None, ge=1.0, le=60.0)


class SimulatorSensorOverrideRequest(BaseModel):
    sensor_id: int
    value: float


class SimulatorEventTriggerRequest(BaseModel):
    room_id: int
    event_kind: Literal["motion_detected", "room_vacant", "high_temp", "dark_room", "smoke_alert"]


class SimulatorDeviceConnectivityRequest(BaseModel):
    device_id: int
    is_online: bool
