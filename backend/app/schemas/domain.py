"""Pydantic request and response schemas for Ambient Home Automation Maestro."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

# ------------------------------------------------------------------------------
# Auth & User Schemas
# ------------------------------------------------------------------------------


class UserRegister(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=6, max_length=72)

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must not exceed 72 UTF-8 bytes.")
        return value


class UserLogin(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=72)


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


class GoogleAuthStatusResponse(BaseModel):
    enabled: bool
    client_configured: bool
    redirect_uri: str
    scopes: list[str]


class GoogleLoginUrlResponse(BaseModel):
    authorization_url: str
    redirect_uri: str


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
    conditions: list[AutomationCondition] | None = Field(default=None, min_length=1)
    actions: list[AutomationAction] | None = Field(default=None, min_length=1)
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


# ------------------------------------------------------------------------------
# Ziva Voice Subsystem Schemas (Stage 1)
# ------------------------------------------------------------------------------

VoiceOperatingMode = Literal["hybrid", "local", "cloud"]
VoiceLanguageCode = Literal["auto", "en-IN", "hi-IN", "mr-IN", "hi-en", "mr-en"]


class VoicePreferenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    preferred_language: str
    dialect_hint: str
    operating_mode: str
    wake_word: str
    tts_voice: str
    store_audio_samples: bool
    consent_for_dataset: bool
    updated_at: datetime


class VoicePreferenceUpdate(BaseModel):
    preferred_language: VoiceLanguageCode | None = None
    dialect_hint: str | None = Field(default=None, min_length=1, max_length=48)
    operating_mode: VoiceOperatingMode | None = None
    tts_voice: str | None = Field(default=None, min_length=1, max_length=64)
    store_audio_samples: bool | None = None
    consent_for_dataset: bool | None = None


class VoiceSessionCreate(BaseModel):
    operating_mode: VoiceOperatingMode | None = None
    preferred_language: VoiceLanguageCode | None = None


class VoiceSessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    session_uuid: str
    user_id: int
    operating_mode: str
    preferred_language: str
    last_detected_language: str | None
    turn_count: int
    is_active: bool
    created_at: datetime
    last_activity_at: datetime


class VoiceTranscribeRequest(BaseModel):
    session_uuid: str | None = None
    audio_base64: str | None = None
    audio_format: Literal["wav", "pcm16", "webm", "ogg"] = "wav"
    sample_rate: int = Field(default=16000, ge=8000, le=48000)
    channels: int = Field(default=1, ge=1, le=2)
    text_hint: str | None = Field(default=None, max_length=1000)
    language_hint: VoiceLanguageCode | None = None


class VoiceTranscribeResponse(BaseModel):
    session_uuid: str | None = None
    vad_speech_detected: bool
    speech_ratio: float
    duration_seconds: float
    asr_provider: str
    asr_status: str
    raw_transcript: str
    normalized_transcript: str
    wake_word_detected: bool
    command_text: str
    detected_language: str
    code_switched: bool
    script_type: str
    dialect_hint: str
    audio_retained: bool = False
    latency_ms: int


class VoiceLanguageEntry(BaseModel):
    code: str
    name: str
    native_name: str
    scripts: list[str]
    stage1_status: Literal["active", "planned"]
    asr_support: str
    code_switching_with_en: bool


class VoiceChatRequest(BaseModel):
    session_uuid: str | None = None
    text: str | None = Field(default=None, max_length=1000)
    audio_base64: str | None = None
    audio_format: Literal["wav", "pcm16", "webm", "ogg"] = "wav"
    sample_rate: int = Field(default=16000, ge=8000, le=48000)
    channels: int = Field(default=1, ge=1, le=2)
    language_hint: VoiceLanguageCode | None = None
    include_tts: bool = True


class VoiceChatResponse(BaseModel):
    session_uuid: str
    turn_id: int
    user_utterance: str
    normalized_utterance: str
    detected_language: str
    response_language: str
    code_switched: bool
    wake_word_detected: bool
    intent: str
    resolved_context: dict[str, Any]
    actions_executed: list[dict[str, Any]]
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    tool_execution_results: list[dict[str, Any]] = Field(default_factory=list)
    assistant_reply: str
    llm_provider: str
    model_used: str = ""
    used_remote_llm: bool
    clarification_required: bool = False
    confirmation_required: bool = False
    tts_provider: str
    tts_audio_base64: str | None = None
    tts_mime_type: str | None = None
    audio_retained: bool = False
    latency_ms: int
    created_at: datetime


class VoiceTurnRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_utterance: str
    normalized_utterance: str
    detected_language: str
    code_switched: bool
    assistant_reply: str
    intent: str
    resolved_context: dict[str, Any]
    actions_executed: list[dict[str, Any]]
    llm_provider: str
    tts_provider: str
    latency_ms: int
    created_at: datetime


class VoiceSpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    language: str = Field(default="en-IN", max_length=24)


class VoiceSpeakResponse(BaseModel):
    provider: str
    language: str
    mime_type: str
    duration_seconds: float
    audio_base64: str | None = None

