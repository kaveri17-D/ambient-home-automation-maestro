# Ziva AI Brain — Function Calling & Tool Security

Ziva uses native structured tool calling (`functionDeclarations` for Gemini, OpenAI `tools` for OpenRouter/Ollama) backed strictly by server-side Pydantic schemas (`backend/app/ai/tool_registry.py`) and user-authenticated execution (`backend/app/ai/tool_executor.py`).

---

## 1. Security & Integrity Guarantees

1. **Authenticated Execution Only:** Every call executes inside an authenticated JWT session (`user_id`).
2. **Strict Ownership Validation:** Smart-home queries (`Room.user_id == user_id`, `Device.room_id IN owned_rooms`), automation rules, and productivity items reject cross-user IDs with `status="blocked"`.
3. **Zero Raw Code / MQTT Execution:** Only the 31 registered tools may execute. Any unregistered tool name (e.g., shell/SQL) is rejected cleanly.
4. **Device Capability Validation:**
   - `brightness` (`1..100`) -> `light` only
   - `target_temp` (`16..30°C`) -> `ac`, `thermostat` only
   - `speed` (`1..3`) -> `fan` only
   - `position` (`0..100`) -> `curtain` only
5. **Sensitive-Action Confirmations:** Unlocking `lock` or disabling/disarming `alarm` / `camera` returns `status="confirmation_required"` and queues `pending_confirmation` until the user explicitly confirms (`yes` / `हाँ` / `हो`).
6. **Honest Summarization:** Tools return structured verification payloads (`status="ok" | "error" | "blocked" | "confirmation_required" | "clarification_required"`). The LLM summarizes actual outcomes without fabricating success.

---

## 2. Registered Tools Reference

### Smart Home (`13` tools)
- `get_rooms` — List rooms owned by the user.
- `get_devices` — Filter user devices by `room_id`, `room_name`, `device_type`, or `only_on`.
- `get_device_state` — Inspect ON/OFF status, `power_watts`, and `state_payload`.
- `control_device` — Toggle ON/OFF and parameters on an online, owned device.
- `set_brightness`, `set_temperature`, `set_fan_speed` — Typed single-parameter controls.
- `control_room`, `control_device_category` — Scoped batch controls with sensitive-action checks.
- `activate_scene` — Presets: `movie_night`, `good_night`, `away`, `morning_wakeup`.
- `create_automation` — Creates persistent `AutomationRule` records for owned sensors/devices.
- `get_sensor_readings` — Reads live indoor sensor values (`temperature`, `humidity`, `light_lux`, `smoke`, `gas`, `power`).
- `get_home_insights` — Calls existing `EnergyOptimizationAgent` & `SafetyMonitoringAgent`.

### Productivity (`10` tools, persisted per `user_id`)
- Reminders: `create_reminder`, `list_reminders`, `update_reminder`, `delete_reminder`
- Alarms: `create_alarm`, `update_alarm`
- Timers: `create_timer`
- Tasks: `create_task`, `list_tasks`, `complete_task`

### Conversation (`4` tools)
- `get_current_time` — Timezone-aware clock (`Asia/Kolkata` default).
- `get_conversation_context` — Returns active rolling summary, recent turns, and last device/room target.
- `set_response_language` — Pins user/session language (`auto`, `en-IN`, `hi-IN`, `mr-IN`, `hi-en`, `mr-en`).
- `request_clarification` — Prompts user when room/device target is ambiguous across multiple rooms.

### Information (`4` tools)
- `get_weather` — Reuses Open-Meteo / OpenWeather WeatherAgent helper.
- `perform_calculation` — Safe AST arithmetic evaluator (zero `eval()`).
- `convert_units` — Celsius/Fahrenheit/Kelvin, km/miles, kg/lbs, W/kW.
- `translate_text` — Bilingual smart-home lexicon lookup + LLM pass-through metadata.
