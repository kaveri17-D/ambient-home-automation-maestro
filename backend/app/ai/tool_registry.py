"""Strict Pydantic-validated tool registry for Stage 5 Ziva function calling."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field

# ------------------------------------------------------------------------------
# Smart Home Tool Parameter Schemas
# ------------------------------------------------------------------------------


class GetRoomsArgs(BaseModel):
    pass


class GetDevicesArgs(BaseModel):
    room_id: int | None = Field(default=None, description="Optional room ID owned by user")
    room_name: str | None = Field(default=None, description="Optional room name filter (e.g. Living Room, Bedroom)")
    device_type: str | None = Field(
        default=None,
        description="Optional device type: light, ac, fan, lock, camera, plug, curtain, thermostat, alarm",
    )
    only_on: bool | None = Field(default=None, description="Filter to devices currently ON or OFF")


class GetDeviceStateArgs(BaseModel):
    device_id: int | None = Field(default=None, description="Exact numeric device ID")
    device_name: str | None = Field(default=None, description="Human device name if ID not known")


class ControlDeviceArgs(BaseModel):
    device_id: int = Field(description="Numeric ID of a user-owned device")
    is_on: bool = Field(description="Desired power/lock state (True=ON/Locked, False=OFF/Unlocked)")
    brightness: int | None = Field(default=None, ge=1, le=100, description="Light brightness percentage 1-100")
    target_temp: int | None = Field(default=None, ge=16, le=30, description="AC/thermostat temperature in Celsius 16-30")
    speed: int | None = Field(default=None, ge=1, le=3, description="Fan speed level 1-3")
    mode: str | None = Field(default=None, max_length=32, description="AC mode e.g. cool, eco, fan")
    position: int | None = Field(default=None, ge=0, le=100, description="Curtain open percentage 0-100")
    confirmed: bool = Field(
        default=False,
        description="Backend-enforced confirmation flag; leave False so the backend safety gate prompts the user.",
    )


class SetBrightnessArgs(BaseModel):
    device_id: int = Field(description="Light device ID")
    brightness: int = Field(ge=1, le=100, description="Brightness percentage (1-100)")


class SetTemperatureArgs(BaseModel):
    device_id: int = Field(description="AC or thermostat device ID")
    target_temp: int = Field(ge=16, le=30, description="Target temperature in Celsius (16-30)")
    mode: str | None = Field(default=None, max_length=32, description="Optional mode: cool or eco")


class SetFanSpeedArgs(BaseModel):
    device_id: int = Field(description="Fan device ID")
    speed: int = Field(ge=1, le=3, description="Fan speed 1 (low), 2 (medium), or 3 (high)")


class ControlRoomArgs(BaseModel):
    room_id: int | None = Field(default=None, description="Room ID owned by user")
    room_name: str | None = Field(default=None, description="Room name e.g. Living Room, Bedroom, Kitchen")
    is_on: bool = Field(description="Turn matching devices in the room ON (True) or OFF (False)")
    device_type: str | None = Field(default=None, description="Optional filter e.g. light, fan, ac")
    brightness: int | None = Field(default=None, ge=1, le=100)
    target_temp: int | None = Field(default=None, ge=16, le=30)
    speed: int | None = Field(default=None, ge=1, le=3)
    confirmed: bool = False


class ControlDeviceCategoryArgs(BaseModel):
    device_type: Literal[
        "light", "ac", "fan", "lock", "camera", "plug", "curtain", "thermostat", "alarm"
    ] = Field(description="Category of devices to control")
    is_on: bool = Field(description="True=ON/armed/locked, False=OFF/disarmed/unlocked")
    room_name: str | None = Field(default=None, description="Optional room scope")
    brightness: int | None = Field(default=None, ge=1, le=100)
    target_temp: int | None = Field(default=None, ge=16, le=30)
    speed: int | None = Field(default=None, ge=1, le=3)
    confirmed: bool = False


class ActivateSceneArgs(BaseModel):
    scene_name: Literal["movie_night", "good_night", "away", "morning_wakeup"] = Field(
        description="Smart home scene preset name"
    )


class CreateAutomationArgs(BaseModel):
    name: str = Field(min_length=2, max_length=140, description="Rule name")
    description: str = Field(default="", max_length=500)
    sensor_type: Literal["temperature", "humidity", "light_lux", "occupancy", "motion", "smoke", "gas", "power"] = "temperature"
    operator: Literal["gt", "gte", "lt", "lte", "eq", "neq"] = "gt"
    threshold: float = 28.0
    room_id: int | None = None
    target_device_id: int = Field(description="Device ID to control when rule fires")
    action_is_on: bool = True
    action_target_temp: int | None = Field(default=None, ge=16, le=30)


class GetSensorReadingsArgs(BaseModel):
    sensor_type: str | None = Field(
        default=None,
        description="Optional filter: temperature, humidity, light_lux, smoke, gas, power, occupancy",
    )
    room_id: int | None = None
    room_name: str | None = None


class GetHomeInsightsArgs(BaseModel):
    kind: Literal["energy", "safety", "all"] = "all"


# ------------------------------------------------------------------------------
# Productivity Tool Schemas
# ------------------------------------------------------------------------------


class CreateReminderArgs(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due_at: str | None = Field(default=None, max_length=64, description="Optional ISO timestamp or human time description")
    notes: str = Field(default="", max_length=500)


class ListRemindersArgs(BaseModel):
    include_completed: bool = False


class UpdateReminderArgs(BaseModel):
    reminder_id: int
    title: str | None = Field(default=None, max_length=200)
    due_at: str | None = Field(default=None, max_length=64)
    is_completed: bool | None = None
    notes: str | None = Field(default=None, max_length=500)


class DeleteReminderArgs(BaseModel):
    reminder_id: int


class CreateAlarmArgs(BaseModel):
    time_of_day: str = Field(min_length=3, max_length=16, description="Time string e.g. 07:00 or 06:30")
    label: str = Field(default="Alarm", max_length=120)
    days_of_week: list[str] = Field(default_factory=list, description="Optional days e.g. ['mon', 'tue']")


class UpdateAlarmArgs(BaseModel):
    alarm_id: int
    time_of_day: str | None = Field(default=None, max_length=16)
    label: str | None = Field(default=None, max_length=120)
    is_enabled: bool | None = None


class CreateTimerArgs(BaseModel):
    duration_seconds: int = Field(ge=1, le=86400, description="Countdown length in seconds")
    label: str = Field(default="Timer", max_length=120)


class CreateTaskArgs(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    priority: Literal["low", "medium", "high"] = "medium"
    due_date: str | None = Field(default=None, max_length=64)


class ListTasksArgs(BaseModel):
    include_completed: bool = False


class CompleteTaskArgs(BaseModel):
    task_id: int


class SaveMemoryArgs(BaseModel):
    category: Literal["preference", "household", "device", "routine", "date", "fact"] = "preference"
    memory_key: str = Field(min_length=2, max_length=160, description="Short canonical key e.g. bedroom_fan_speed")
    content: str = Field(min_length=2, max_length=2000, description="Human-readable memory text")
    metadata_json: dict[str, Any] = Field(default_factory=dict, description="Optional structured preference data e.g. {'room':'bedroom','device_type':'fan','speed':2}")


class GetMemoriesArgs(BaseModel):
    query: str | None = Field(default=None, max_length=200)
    category: Literal["preference", "household", "device", "routine", "date", "fact"] | None = None


class UpdateMemoryArgs(BaseModel):
    memory_id: int | None = Field(default=None, description="Numeric memory ID if known")
    memory_key: str | None = Field(default=None, min_length=2, max_length=160, description="Canonical memory key e.g. morning_wakeup_time")
    content: str = Field(min_length=2, max_length=2000)
    category: Literal["preference", "household", "device", "routine", "date", "fact"] | None = None


class DeleteMemoryArgs(BaseModel):
    memory_id: int | None = None
    memory_key: str | None = None


class CreateCalendarEventArgs(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    start_at_iso: str = Field(description="ISO-8601 start datetime e.g. 2026-12-15T10:00:00+05:30")
    end_at_iso: str | None = Field(default=None, description="Optional ISO-8601 end datetime")
    location: str = Field(default="", max_length=160)
    description: str = Field(default="", max_length=1000)
    recurrence: Literal["none", "daily", "weekly", "monthly"] = "none"


class ListCalendarEventsArgs(BaseModel):
    days_ahead: int = Field(default=7, ge=1, le=90)


class DeleteCalendarEventArgs(BaseModel):
    event_id: int


class ScheduleDeviceActionArgs(BaseModel):
    device_id: int = Field(description="Numeric ID of a user-owned device")
    title: str = Field(min_length=2, max_length=200, description="Short schedule description")
    is_on: bool = Field(description="Target ON/OFF state")
    brightness: int | None = Field(default=None, ge=1, le=100)
    target_temp: int | None = Field(default=None, ge=16, le=30)
    speed: int | None = Field(default=None, ge=1, le=3)
    delay_minutes: int | None = Field(default=None, ge=1, le=10080, description="Relative delay in minutes")
    run_at_iso: str | None = Field(default=None, description="Explicit ISO-8601 execution datetime")
    recurrence: Literal["once", "daily", "weekdays"] = "once"
    confirmed: bool = False


class ListScheduledActionsArgs(BaseModel):
    pass


# ------------------------------------------------------------------------------
# Conversation & Information Tool Schemas
# ------------------------------------------------------------------------------


class GetCurrentTimeArgs(BaseModel):
    timezone_name: str = Field(default="Asia/Kolkata", max_length=64)


class GetConversationContextArgs(BaseModel):
    pass


class SetResponseLanguageArgs(BaseModel):
    language_code: Literal["auto", "en-IN", "hi-IN", "mr-IN", "hi-en", "mr-en"]


class RequestClarificationArgs(BaseModel):
    question: str = Field(min_length=3, max_length=400, description="Natural clarifying question in user's language")
    candidate_device_ids: list[int] = Field(default_factory=list)
    action_template: dict[str, Any] = Field(default_factory=dict)


class GetWeatherArgs(BaseModel):
    pass


class PerformCalculationArgs(BaseModel):
    expression: str = Field(min_length=1, max_length=120, description="Arithmetic expression e.g. (24 * 1.8) + 32")


class ConvertUnitsArgs(BaseModel):
    value: float
    from_unit: str = Field(max_length=24)
    to_unit: str = Field(max_length=24)


class TranslateTextArgs(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    target_language: Literal["en-IN", "hi-IN", "mr-IN", "hi-en", "mr-en"]


@dataclass(frozen=True, slots=True)
class RegisteredTool:
    name: str
    category: Literal["smart_home", "productivity", "conversation", "information"]
    description: str
    args_model: type[BaseModel]


REGISTERED_TOOLS: dict[str, RegisteredTool] = {
    "get_rooms": RegisteredTool("get_rooms", "smart_home", "List all rooms owned by the current user.", GetRoomsArgs),
    "get_devices": RegisteredTool("get_devices", "smart_home", "List smart-home devices owned by the user with optional filters.", GetDevicesArgs),
    "get_device_state": RegisteredTool("get_device_state", "smart_home", "Get live ON/OFF state and payload parameters for one user device.", GetDeviceStateArgs),
    "control_device": RegisteredTool(
        "control_device",
        "smart_home",
        "Turn a user device ON/OFF or set brightness/target_temp/speed/mode/position. For locks/alarms/cameras, calling this safely intercepts unlocking/disarming and arms user confirmation.",
        ControlDeviceArgs,
    ),
    "set_brightness": RegisteredTool("set_brightness", "smart_home", "Set brightness (1-100%) on a user light.", SetBrightnessArgs),
    "set_temperature": RegisteredTool("set_temperature", "smart_home", "Set target temperature (16-30°C) on a user AC or thermostat.", SetTemperatureArgs),
    "set_fan_speed": RegisteredTool("set_fan_speed", "smart_home", "Change ONLY the fan speed level (1-3) when a specific speed is requested; use control_device for ON/OFF.", SetFanSpeedArgs),
    "control_room": RegisteredTool("control_room", "smart_home", "Control devices inside a specific user-owned room.", ControlRoomArgs),
    "control_device_category": RegisteredTool("control_device_category", "smart_home", "Control all devices of a category (e.g. light, fan, ac).", ControlDeviceCategoryArgs),
    "activate_scene": RegisteredTool("activate_scene", "smart_home", "Activate movie_night, good_night, away, or morning_wakeup scene.", ActivateSceneArgs),
    "create_automation": RegisteredTool("create_automation", "smart_home", "Create a sensor-triggered automation rule for a user device.", CreateAutomationArgs),
    "get_sensor_readings": RegisteredTool("get_sensor_readings", "smart_home", "Fetch live indoor sensor telemetry (temperature, humidity, smoke, lux, power).", GetSensorReadingsArgs),
    "get_home_insights": RegisteredTool("get_home_insights", "smart_home", "Run EnergyOptimizationAgent and SafetyMonitoringAgent checks.", GetHomeInsightsArgs),
    "create_reminder": RegisteredTool("create_reminder", "productivity", "Save a personal reminder for the authenticated user.", CreateReminderArgs),
    "list_reminders": RegisteredTool("list_reminders", "productivity", "List saved reminders for the authenticated user.", ListRemindersArgs),
    "update_reminder": RegisteredTool("update_reminder", "productivity", "Update or mark a user reminder completed.", UpdateReminderArgs),
    "delete_reminder": RegisteredTool("delete_reminder", "productivity", "Delete a user reminder by ID.", DeleteReminderArgs),
    "create_alarm": RegisteredTool("create_alarm", "productivity", "Create an alarm at time_of_day for the user.", CreateAlarmArgs),
    "update_alarm": RegisteredTool("update_alarm", "productivity", "Enable, disable, or edit a user alarm.", UpdateAlarmArgs),
    "create_timer": RegisteredTool("create_timer", "productivity", "Start a countdown timer in seconds.", CreateTimerArgs),
    "create_task": RegisteredTool("create_task", "productivity", "Create a personal to-do task.", CreateTaskArgs),
    "list_tasks": RegisteredTool("list_tasks", "productivity", "List the user's tasks.", ListTasksArgs),
    "complete_task": RegisteredTool("complete_task", "productivity", "Mark a user task completed.", CompleteTaskArgs),
    "save_memory": RegisteredTool("save_memory", "productivity", "Save a NEW durable user preference, household fact, or routine memory.", SaveMemoryArgs),
    "get_memories": RegisteredTool("get_memories", "productivity", "Retrieve saved user memories and preferences.", GetMemoriesArgs),
    "update_memory": RegisteredTool("update_memory", "productivity", "Update an EXISTING user memory or preference by memory_id or memory_key.", UpdateMemoryArgs),
    "delete_memory": RegisteredTool("delete_memory", "productivity", "Forget/delete a user memory by ID or memory_key.", DeleteMemoryArgs),
    "create_calendar_event": RegisteredTool("create_calendar_event", "productivity", "Create a calendar event and check schedule conflicts.", CreateCalendarEventArgs),
    "list_calendar_events": RegisteredTool("list_calendar_events", "productivity", "List today's and upcoming calendar events.", ListCalendarEventsArgs),
    "delete_calendar_event": RegisteredTool("delete_calendar_event", "productivity", "Delete a user calendar event by ID.", DeleteCalendarEventArgs),
    "schedule_device_action": RegisteredTool("schedule_device_action", "smart_home", "Schedule a delayed or recurring device action (e.g. turn off in 10 minutes or tomorrow 7 AM).", ScheduleDeviceActionArgs),
    "list_scheduled_actions": RegisteredTool("list_scheduled_actions", "smart_home", "List pending or past scheduled device actions.", ListScheduledActionsArgs),
    "get_current_time": RegisteredTool("get_current_time", "conversation", "Get current local date & time.", GetCurrentTimeArgs),
    "get_conversation_context": RegisteredTool("get_conversation_context", "conversation", "Inspect active session memory, summary, last target device/room, and recent requests.", GetConversationContextArgs),
    "set_response_language": RegisteredTool("set_response_language", "conversation", "Update preferred response language for this session/user.", SetResponseLanguageArgs),
    "request_clarification": RegisteredTool("request_clarification", "conversation", "Ask the user to clarify an ambiguous room or device before mutating state.", RequestClarificationArgs),
    "get_weather": RegisteredTool("get_weather", "information", "Fetch live outdoor weather conditions.", GetWeatherArgs),
    "perform_calculation": RegisteredTool("perform_calculation", "information", "Safely compute mathematical expressions.", PerformCalculationArgs),
    "convert_units": RegisteredTool("convert_units", "information", "Convert common temperature, distance, mass, or energy units.", ConvertUnitsArgs),
    "translate_text": RegisteredTool("translate_text", "information", "Look up bilingual smart-home terminology/phrases across EN/HI/MR.", TranslateTextArgs),
}


def _clean_json_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Strip Pydantic `$defs` or `title` noise for clean cross-provider tool specs."""
    props: dict[str, Any] = {}
    for key, val in (schema.get("properties") or {}).items():
        if not isinstance(val, dict):
            continue
        item: dict[str, Any] = {}
        if "anyOf" in val:
            non_null = [v for v in val["anyOf"] if v.get("type") != "null"]
            base = non_null[0] if non_null else {"type": "string"}
            item.update(base)
        else:
            for k in ("type", "description", "enum", "items"):
                if k in val:
                    item[k] = val[k]
        if "description" in val:
            item["description"] = val["description"]
        item.setdefault("type", "string")
        props[key] = item
    cleaned: dict[str, Any] = {"type": "object", "properties": props}
    if schema.get("required"):
        cleaned["required"] = list(schema["required"])
    return cleaned


def get_openai_tool_schemas() -> list[dict[str, Any]]:
    """Export all registered tools in OpenAI/OpenRouter/Gemini-convertible function schema."""
    out: list[dict[str, Any]] = []
    for tool in REGISTERED_TOOLS.values():
        raw_schema = tool.args_model.model_json_schema()
        out.append(
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": _clean_json_schema(raw_schema),
                },
            }
        )
    return out


_CORE_HOME_TOOLS = {
    "control_device",
    "set_brightness",
    "set_temperature",
    "set_fan_speed",
    "control_room",
    "control_device_category",
    "activate_scene",
    "get_devices",
    "get_sensor_readings",
    "request_clarification",
}

_MUTATION_HINTS = (
    "turn on", "turn off", "switch on", "switch off", "dim ", "set ", "unlock", "lock ",
    "chalu", "band", "karo", "kar de", "kar ", "चालू", "बंद", "बन्द", "करो", "कर दो",
    "करा", "कर.", "सेट", "जलाओ", "बुझाओ", "बढ़ा", "कम कर", "लाव", "लावा", "कमी कर", "वाढव",
    "डिग्री", "percent", "%",
)
_QUERY_HINTS = ("list", "show", "status", "which", "offline", "check", "कितने", "किती", "कोणते", "तपास", "माहिती", "तापमान", "temperature", "humidity", "preferred", "preference")


def select_tools_for_turn(utterance: str, *, compact: bool = False) -> list[dict[str, Any]]:
    """Return full 40 tools or a compact intent-routed subset for small local 4B models."""
    all_schemas = get_openai_tool_schemas()
    if not compact:
        return all_schemas
    low = (utterance or "").lower()
    selected = set(_CORE_HOME_TOOLS)
    if any(k in low for k in _MUTATION_HINTS) and not any(q in low for q in _QUERY_HINTS):
        selected.discard("get_devices")
    is_reminder_req = any(
        k in low for k in ("remind", "याद दिला", "आठवण करून", "alarm", "timer", "task", "wake", "uthav", "उठा", "उठव", "अलार्म", "वाजता", "बजे", "रिमाइंडर")
    )
    if any(
        k in low
        for k in (
            "remember", "forget", "prefer", "usual", "memory", "yaad", "याद", "लक्षात",
            "my name", "i like", "i live", "favorite", "favourite", "always ", "preference",
            "what is my", "who am i", "save ", "note that", "update my", "change my",
            "मेरा नाम", "मुझे पसंद", "माझं नाव", "मला आवडतं", "बदल",
        )
    ) and not ("याद दिला" in low or "remind" in low):
        selected.update({"save_memory", "get_memories", "update_memory", "delete_memory"})
    if is_reminder_req:
        selected.update({"create_reminder", "list_reminders", "create_alarm", "create_timer", "create_task", "list_tasks"})
    if any(k in low for k in ("language", "marathi", "hindi", "english", "मराठी", "हिंदी", "बोला", "बोल")):
        selected.add("set_response_language")
    if any(k in low for k in ("calendar", "meeting", "schedule", "after ", "minutes", "मिनट", "नंबर", "pm", "am")):
        selected.update({"create_calendar_event", "list_calendar_events", "schedule_device_action", "list_scheduled_actions"})
    if any(k in low for k in ("weather", "mausam", "हवामान", "rain", "पाऊस", "बारिश", "temperature outside")):
        selected.add("get_weather")
    if any(k in low for k in ("calculate", "convert", "translate", "time", "baje", "कितने बजे", "अनुवाद", "भाषांतर")):
        selected.update({"get_current_time", "perform_calculation", "convert_units", "translate_text"})
    if any(k in low for k in ("automation", "rule", "insight", "energy", "offline", "room")):
        selected.update({"create_automation", "get_home_insights", "get_rooms"})
    return [s for s in all_schemas if s["function"]["name"] in selected]
