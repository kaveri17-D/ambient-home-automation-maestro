# Ziva Stage 4 — Smart Home Tool Integration Plan (`STAGE4_TOOL_PLAN.md`)

**Baseline Commit:** `b850906` (Stage 3)  
**Target:** Connect Ziva's multilingual conversation layer to granular, validated smart-home tools across English (`en-IN`), Hindi (`hi-IN`), Marathi (`mr-IN`), Hinglish (`hi-en`), and Marathinglish (`mr-en`) without breaking existing REST/WS/LangGraph APIs.

---

## 1. Inspected Backend Models & Execution Contracts

- `Room` (`backend/app/models/domain.py`): `id`, `user_id`, `name`, `target_temperature`, `is_occupied`
- `Device`: `id`, `room_id`, `name`, `device_type` (`light`, `ac`, `fan`, `lock`, `camera`, `plug`, `curtain`, `thermostat`, `alarm`), `is_online`, `is_on`, `state_payload` (`brightness`, `speed`, `target_temp`, `mode`, `position`, `locked`), `power_watts`
- `Sensor`: `id`, `room_id`, `name`, `sensor_type` (`temperature`, `humidity`, `light_lux`, `occupancy`, `motion`, `smoke`, `gas`, `power`), `unit`, `current_value`
- `AutomationRule`: `id`, `user_id`, `name`, `is_enabled`, `trigger_type`, `conditions`, `actions`
- Execution entrypoints: `control_device(..., source="voice_assistant", mqtt_publisher=mqtt_bridge)` and `run_rule_manually(db, rule, mqtt_publisher=mqtt_bridge)` — all strictly scoped to `current_user.id`.

---

## 2. Stage 4 Tool Architecture (`backend/app/voice/tool_router/`)

| Tool Category | Capabilities | Multilingual Examples |
|---|---|---|
| **1. Granular Parameter Controls** | Light `brightness` (`1–100%`), AC/thermostat `target_temp` (`16–30°C`) + `mode` (`cool`/`eco`), Fan `speed` (`1`–`3`) | `"dim living room light to 30%"`, `"बेडरूम की लाइट 50% कर दो"`, `"एसी 22 डिग्री पर कर दो"`, `"पंख्याचा वेग 3 कर"`, `"set fan speed to high"` |
| **2. Room-Wide & Category Batch Actions** | All devices of a category in a room or across owned rooms | `"turn off all lights in the living room"`, `"सगळे दिवे बंद कर"`, `"घर की सारी बत्तियां बंद कर दो"` |
| **3. Scene & Automation Rules** | Built-in scenes (`Movie Night`, `Good Night`/`Sleep`, `Away`, `Morning`) + run/enable/disable/list saved `AutomationRule`s | `"activate Movie Night mode"`, `"गुड नाइट सीन चालू कर दो"`, `"स्लीप मोड लाव"`, `"enable High Temperature Cooling"` |
| **4. Live Read/Status Tools** | Query specific device state, active lights/devices list, or room sensor telemetry (`temperature`, `humidity`, `lux`, `smoke`) | `"is the bedroom fan on?"`, `"हॉल का तापमान क्या है?"`, `"कोणते दिवे चालू आहेत?"` |
| **5. Safety & Ambiguity Guardrails** | Whole-home power-off / security (`lock`/`alarm`) confirmation via `pending_confirmation` in `VoiceSession.context_state`; multi-room device ambiguity clarification via `pending_clarification` | Ambiguous `"turn on the light"` (with no room context) → asks which room's light; whole-home `"turn off everything"` → asks confirmation (`हाँ`/`हो`/`yes`) |

---

## 3. Frontend & Verification Scope

- **Frontend (`ziva-speech-panel.tsx` & `types/ambient.ts`):** Render granular parameter chips (`Brightness 30%`, `22°C`, `Speed 3`), tool-call badges (`scene_triggered`, `automation_rule`), and clarification/confirmation banners while syncing Dashboard cards via `refreshAll()`.
- **Tests (`backend/tests/test_voice_stage4.py`):** Verify parameterized controls, batch actions, scenes, automation rules, live sensor/device queries, confirmation & clarification multi-turn resolution, and cross-user isolation.
