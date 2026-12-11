"""User-authenticated, ownership-validated backend executor for Stage 5 Ziva tools."""

from __future__ import annotations

import ast
import operator
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.agents.insights import compute_energy_insights, compute_safety_status
from app.agents.weather_tool import fetch_outdoor_weather
from app.ai.schemas import ToolCallSpec, ToolExecutionResult
from app.ai.tool_registry import REGISTERED_TOOLS
from app.iot.mqtt_bridge import mqtt_bridge
from app.models import (
    AutomationRule,
    Device,
    Room,
    Sensor,
    VoicePreference,
    VoiceSession,
    ZivaAlarm,
    ZivaReminder,
    ZivaTask,
    ZivaTimer,
)
from app.services.device_service import control_device

SENSITIVE_DISABLE_TYPES = {"lock", "alarm", "camera"}

_SAFE_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_SAFE_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}

_PHRASE_LEXICON: dict[str, dict[str, str]] = {
    "turn on the lights": {"hi-IN": "लाइट चालू कर दो", "mr-IN": "दिवे चालू कर", "en-IN": "Turn on the lights"},
    "turn off the lights": {"hi-IN": "लाइट बंद कर दो", "mr-IN": "दिवे बंद कर", "en-IN": "Turn off the lights"},
    "turn on the fan": {"hi-IN": "पंखा चालू कर दो", "mr-IN": "पंखा चालू कर", "en-IN": "Turn on the fan"},
    "turn off the fan": {"hi-IN": "पंखा बंद कर दो", "mr-IN": "पंखा बंद कर", "en-IN": "Turn off the fan"},
    "what is the temperature": {"hi-IN": "तापमान कितना है?", "mr-IN": "तापमान किती आहे?", "en-IN": "What is the temperature?"},
    "good morning": {"hi-IN": "सुप्रभात", "mr-IN": "शुभ सकाळ", "en-IN": "Good morning"},
    "good night": {"hi-IN": "शुभ रात्रि", "mr-IN": "शुभ रात्री", "en-IN": "Good night"},
}


def _safe_eval_math(expression: str) -> float:
    node = ast.parse(expression.strip(), mode="eval")

    def _eval(n: ast.AST) -> float:
        if isinstance(n, ast.Expression):
            return _eval(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return float(n.value)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _SAFE_UNARY_OPS:
            return float(_SAFE_UNARY_OPS[type(n.op)](_eval(n.operand)))
        if isinstance(n, ast.BinOp) and type(n.op) in _SAFE_BIN_OPS:
            left = _eval(n.left)
            right = _eval(n.right)
            if isinstance(n.op, ast.Pow) and abs(right) > 12:
                raise ValueError("Exponent too large.")
            if isinstance(n.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                raise ValueError("Division by zero.")
            return float(_SAFE_BIN_OPS[type(n.op)](left, right))
        raise ValueError("Unsupported mathematical expression.")

    return round(_eval(node), 6)


def _validate_capabilities(device: Device, state_payload: dict[str, Any]) -> str | None:
    dtype = device.device_type
    if "brightness" in state_payload and dtype != "light":
        return f"Device '{device.name}' ({dtype}) does not support brightness."
    if "target_temp" in state_payload and dtype not in {"ac", "thermostat"}:
        return f"Device '{device.name}' ({dtype}) does not support target_temp."
    if "speed" in state_payload and dtype != "fan":
        return f"Device '{device.name}' ({dtype}) does not support fan speed."
    if "position" in state_payload and dtype != "curtain":
        return f"Device '{device.name}' ({dtype}) does not support curtain position."
    return None


def _is_sensitive_action(device: Device, is_on: bool) -> bool:
    return device.device_type in SENSITIVE_DISABLE_TYPES and is_on is False


def _serialize_action(device: Device) -> dict[str, Any]:
    return {
        "device_id": device.id,
        "device_name": device.name,
        "room_id": device.room_id,
        "device_type": device.device_type,
        "is_on": device.is_on,
        "state_payload": dict(device.state_payload or {}),
    }


def _build_pending_confirmation_payload(
    *,
    user_id: int,
    session_uuid: str,
    reason: str,
    actions: list[dict[str, Any]],
    ttl_seconds: int = 180,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "confirmation_id": uuid.uuid4().hex,
        "user_id": user_id,
        "session_uuid": session_uuid,
        "created_at": now.isoformat(),
        "expires_at": (now + timedelta(seconds=ttl_seconds)).isoformat(),
        "reason": reason,
        "actions": actions,
    }


def _find_owned_room(
    rooms: list[Room],
    *,
    room_id: int | None = None,
    room_name: str | None = None,
) -> Room | None:
    if room_id is not None:
        return next((r for r in rooms if r.id == room_id), None)
    if room_name:
        target = room_name.strip().lower()
        for r in rooms:
            if r.name.lower() == target or target in r.name.lower():
                return r
    return None


async def execute_tool_call(
    db: Session,
    *,
    user_id: int,
    session: VoiceSession,
    tool_call: ToolCallSpec,
    context_summary_snapshot: dict[str, Any],
    backend_verified_confirmation: bool = False,
) -> ToolExecutionResult:
    """Strictly validate, authorize, and execute a single Stage 5 Ziva tool call."""
    reg = REGISTERED_TOOLS.get(tool_call.name)
    if reg is None:
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="blocked",
            error=f"Tool '{tool_call.name}' is not registered.",
        )

    try:
        args = reg.args_model.model_validate(tool_call.arguments)
    except ValidationError as exc:
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="error",
            error=f"Invalid tool arguments: {exc.errors()[0].get('msg', 'validation failed')}",
        )

    # Strict per-user scoping on all smart-home objects
    rooms = list(db.scalars(select(Room).where(Room.user_id == user_id)))
    room_map = {r.id: r for r in rooms}
    room_ids = list(room_map.keys())
    devices = list(db.scalars(select(Device).where(Device.room_id.in_(room_ids)))) if room_ids else []
    dev_map = {d.id: d for d in devices}

    # ------------------------------------------------------------------
    # Smart Home Tools
    # ------------------------------------------------------------------
    if tool_call.name == "get_rooms":
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={
                "rooms": [
                    {
                        "id": r.id,
                        "name": r.name,
                        "floor": r.floor,
                        "room_type": r.room_type,
                        "is_occupied": r.is_occupied,
                        "target_temperature": r.target_temperature,
                    }
                    for r in rooms
                ]
            },
        )

    if tool_call.name == "get_devices":
        target_room = _find_owned_room(rooms, room_id=args.room_id, room_name=args.room_name)
        if (args.room_id is not None or args.room_name) and target_room is None:
            return ToolExecutionResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                status="error",
                error="Matching room not found for current user.",
            )
        filtered = [
            {
                "id": d.id,
                "name": d.name,
                "room_id": d.room_id,
                "room_name": room_map[d.room_id].name if d.room_id in room_map else "",
                "device_type": d.device_type,
                "is_online": d.is_online,
                "is_on": d.is_on,
                "state_payload": dict(d.state_payload or {}),
            }
            for d in devices
            if (target_room is None or d.room_id == target_room.id)
            and (args.device_type is None or d.device_type == args.device_type.lower())
            and (args.only_on is None or d.is_on is args.only_on)
        ]
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"devices": filtered, "count": len(filtered)},
        )

    if tool_call.name == "get_device_state":
        dev = dev_map.get(args.device_id) if args.device_id is not None else None
        if dev is None and args.device_name:
            name_low = args.device_name.strip().lower()
            dev = next(
                (d for d in devices if d.name.lower() == name_low or name_low in d.name.lower()),
                None,
            )
        if dev is None:
            return ToolExecutionResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                status="blocked" if args.device_id is not None else "error",
                error="Device not found or not owned by current user.",
            )
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={
                "device": {
                    **_serialize_action(dev),
                    "is_online": dev.is_online,
                    "power_watts": dev.power_watts,
                }
            },
        )

    if tool_call.name in {"control_device", "set_brightness", "set_temperature", "set_fan_speed"}:
        dev = dev_map.get(args.device_id)
        if dev is None:
            return ToolExecutionResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                status="blocked",
                error=f"Unauthorized or nonexistent device_id={args.device_id}.",
            )
        if not dev.is_online:
            return ToolExecutionResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                status="error",
                error=f"Device '{dev.name}' is currently offline.",
            )

        payload: dict[str, Any] = {}
        is_on = True if tool_call.name != "control_device" else bool(args.is_on)
        if getattr(args, "brightness", None) is not None:
            payload["brightness"] = int(args.brightness)
        if getattr(args, "target_temp", None) is not None:
            payload["target_temp"] = int(args.target_temp)
        if getattr(args, "speed", None) is not None:
            payload["speed"] = int(args.speed)
        if getattr(args, "mode", None):
            payload["mode"] = str(args.mode)
        if getattr(args, "position", None) is not None:
            payload["position"] = int(args.position)

        cap_err = _validate_capabilities(dev, payload)
        if cap_err:
            return ToolExecutionResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                status="error",
                error=cap_err,
            )

        if _is_sensitive_action(dev, is_on) and not backend_verified_confirmation:
            pending_act = {
                "device_id": dev.id,
                "device_name": dev.name,
                "device_type": dev.device_type,
                "is_on": is_on,
                "state_payload": {"locked": False} if dev.device_type == "lock" else {"armed": False},
            }
            pending_payload = _build_pending_confirmation_payload(
                user_id=user_id,
                session_uuid=session.session_uuid,
                reason=f"Sensitive action on {dev.name}",
                actions=[pending_act],
            )
            return ToolExecutionResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                status="confirmation_required",
                data={
                    "requires_confirmation": True,
                    "device_name": dev.name,
                    "device_type": dev.device_type,
                    "confirmation_id": pending_payload["confirmation_id"],
                    "expires_at": pending_payload["expires_at"],
                    "message": f"Backend confirmation gate armed for {dev.name}; device was NOT modified. Ask user to reply yes/no to confirm.",
                    "pending_confirmation": pending_payload,
                },
            )

        if dev.device_type == "lock":
            payload["locked"] = bool(is_on)
        updated = await control_device(
            db,
            dev,
            is_on=is_on,
            state_payload=payload,
            source="voice_assistant",
            manual_override_minutes=15,
            mqtt_publisher=mqtt_bridge,
        )
        act_record = _serialize_action(updated)
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"device": act_record},
            actions_executed=[act_record],
        )

    if tool_call.name in {"control_room", "control_device_category"}:
        target_room = _find_owned_room(
            rooms,
            room_id=getattr(args, "room_id", None),
            room_name=getattr(args, "room_name", None),
        )
        if tool_call.name == "control_room" and target_room is None:
            return ToolExecutionResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                status="error",
                error="Specified room not found for current user.",
            )
        candidates = [
            d
            for d in devices
            if d.is_online
            and (target_room is None or d.room_id == target_room.id)
            and (args.device_type is None or d.device_type == args.device_type.lower())
        ]
        if not candidates:
            return ToolExecutionResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                status="error",
                error="No matching online devices found.",
            )

        sensitive = [d for d in candidates if _is_sensitive_action(d, args.is_on)]
        if sensitive and not backend_verified_confirmation:
            pending_actions = [
                {
                    "device_id": d.id,
                    "device_name": d.name,
                    "device_type": d.device_type,
                    "is_on": args.is_on,
                    "state_payload": {"locked": False} if d.device_type == "lock" else {},
                }
                for d in candidates
            ]
            pending_payload = _build_pending_confirmation_payload(
                user_id=user_id,
                session_uuid=session.session_uuid,
                reason=f"Sensitive batch action across {len(pending_actions)} device(s)",
                actions=pending_actions,
            )
            return ToolExecutionResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                status="confirmation_required",
                data={
                    "requires_confirmation": True,
                    "affected_count": len(pending_actions),
                    "confirmation_id": pending_payload["confirmation_id"],
                    "expires_at": pending_payload["expires_at"],
                    "pending_confirmation": pending_payload,
                },
            )

        executed: list[dict[str, Any]] = []
        for dev in candidates:
            patch: dict[str, Any] = {}
            if args.brightness is not None and dev.device_type == "light":
                patch["brightness"] = int(args.brightness)
            if args.target_temp is not None and dev.device_type in {"ac", "thermostat"}:
                patch["target_temp"] = int(args.target_temp)
            if args.speed is not None and dev.device_type == "fan":
                patch["speed"] = int(args.speed)
            updated = await control_device(
                db,
                dev,
                is_on=bool(args.is_on),
                state_payload=patch,
                source="voice_assistant",
                manual_override_minutes=15,
                mqtt_publisher=mqtt_bridge,
            )
            executed.append(_serialize_action(updated))

        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"updated_count": len(executed), "devices": executed},
            actions_executed=executed,
        )

    if tool_call.name == "activate_scene":
        scene_key = args.scene_name
        planned: list[tuple[Device, bool, dict[str, Any]]] = []
        for d in devices:
            if not d.is_online:
                continue
            if scene_key == "movie_night":
                if d.device_type == "light":
                    planned.append((d, True, {"brightness": 20}))
                elif d.device_type == "curtain":
                    planned.append((d, False, {"position": 0}))
                elif d.device_type == "ac":
                    planned.append((d, True, {"mode": "cool", "target_temp": 22}))
            elif scene_key == "good_night":
                if d.device_type in {"light", "plug", "fan"}:
                    planned.append((d, False, {}))
                elif d.device_type == "lock":
                    planned.append((d, True, {"locked": True}))
                elif d.device_type == "ac":
                    planned.append((d, True, {"mode": "eco", "target_temp": 23}))
            elif scene_key == "away":
                if d.device_type in {"light", "ac", "fan", "plug"}:
                    planned.append((d, False, {}))
                elif d.device_type == "lock":
                    planned.append((d, True, {"locked": True}))
                elif d.device_type == "camera":
                    planned.append((d, True, {"armed": True}))
            elif scene_key == "morning_wakeup":
                if d.device_type == "curtain":
                    planned.append((d, True, {"position": 100}))
                elif d.device_type == "light":
                    planned.append((d, True, {"brightness": 75}))

        executed = []
        for d, next_on, patch in planned:
            updated = await control_device(
                db,
                d,
                is_on=next_on,
                state_payload=patch,
                source="voice_assistant",
                manual_override_minutes=15,
                mqtt_publisher=mqtt_bridge,
            )
            executed.append(_serialize_action(updated))

        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"scene_name": scene_key, "updated_count": len(executed)},
            actions_executed=executed,
        )

    if tool_call.name == "create_automation":
        dev = dev_map.get(args.target_device_id)
        if dev is None:
            return ToolExecutionResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                status="blocked",
                error="target_device_id does not belong to authenticated user.",
            )
        rule_room_id = args.room_id if args.room_id in room_map else dev.room_id
        action_payload: dict[str, Any] = {}
        if args.action_target_temp is not None and dev.device_type in {"ac", "thermostat"}:
            action_payload["target_temp"] = int(args.action_target_temp)
        rule = AutomationRule(
            user_id=user_id,
            name=args.name.strip(),
            description=args.description.strip(),
            is_enabled=True,
            trigger_type="sensor",
            conditions=[
                {
                    "kind": "sensor",
                    "sensor_type": args.sensor_type,
                    "room_id": rule_room_id,
                    "operator": args.operator,
                    "threshold": args.threshold,
                }
            ],
            actions=[
                {
                    "device_id": dev.id,
                    "is_on": bool(args.action_is_on),
                    "state_payload": action_payload,
                }
            ],
        )
        db.add(rule)
        db.commit()
        db.refresh(rule)
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"rule_id": rule.id, "name": rule.name, "is_enabled": rule.is_enabled},
        )

    if tool_call.name == "get_sensor_readings":
        target_room = _find_owned_room(rooms, room_id=args.room_id, room_name=args.room_name)
        sensors = list(db.scalars(select(Sensor).where(Sensor.room_id.in_(room_ids)))) if room_ids else []
        rows = [
            {
                "id": s.id,
                "name": s.name,
                "room_id": s.room_id,
                "room_name": room_map[s.room_id].name if s.room_id in room_map else "",
                "sensor_type": s.sensor_type,
                "value": s.current_value,
                "unit": s.unit,
                "is_online": s.is_online,
            }
            for s in sensors
            if (args.sensor_type is None or s.sensor_type == args.sensor_type)
            and (target_room is None or s.room_id == target_room.id)
        ]
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"sensors": rows, "count": len(rows)},
        )

    if tool_call.name == "get_home_insights":
        data: dict[str, Any] = {}
        if args.kind in {"energy", "all"}:
            data["energy"] = compute_energy_insights(db, user_id)
        if args.kind in {"safety", "all"}:
            data["safety"] = compute_safety_status(db, user_id)
        return ToolExecutionResult(tool_call_id=tool_call.id, name=tool_call.name, status="ok", data=data)

    # ------------------------------------------------------------------
    # Productivity Tools (User-scoped PostgreSQL/SQLite persistence)
    # ------------------------------------------------------------------
    if tool_call.name == "create_reminder":
        row = ZivaReminder(user_id=user_id, title=args.title.strip(), due_at=args.due_at, notes=args.notes)
        db.add(row)
        db.commit()
        db.refresh(row)
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"reminder": {"id": row.id, "title": row.title, "due_at": row.due_at, "is_completed": row.is_completed}},
        )

    if tool_call.name == "list_reminders":
        stmt = select(ZivaReminder).where(ZivaReminder.user_id == user_id)
        if not args.include_completed:
            stmt = stmt.where(ZivaReminder.is_completed.is_(False))
        items = list(db.scalars(stmt.order_by(desc(ZivaReminder.created_at)).limit(20)))
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={
                "reminders": [
                    {"id": r.id, "title": r.title, "due_at": r.due_at, "is_completed": r.is_completed}
                    for r in items
                ]
            },
        )

    if tool_call.name == "update_reminder":
        row = db.scalar(select(ZivaReminder).where(ZivaReminder.id == args.reminder_id, ZivaReminder.user_id == user_id))
        if row is None:
            return ToolExecutionResult(tool_call_id=tool_call.id, name=tool_call.name, status="error", error="Reminder not found.")
        if args.title is not None:
            row.title = args.title.strip()
        if args.due_at is not None:
            row.due_at = args.due_at
        if args.is_completed is not None:
            row.is_completed = args.is_completed
        if args.notes is not None:
            row.notes = args.notes
        db.commit()
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"reminder": {"id": row.id, "title": row.title, "due_at": row.due_at, "is_completed": row.is_completed}},
        )

    if tool_call.name == "delete_reminder":
        row = db.scalar(select(ZivaReminder).where(ZivaReminder.id == args.reminder_id, ZivaReminder.user_id == user_id))
        if row is None:
            return ToolExecutionResult(tool_call_id=tool_call.id, name=tool_call.name, status="error", error="Reminder not found.")
        db.delete(row)
        db.commit()
        return ToolExecutionResult(tool_call_id=tool_call.id, name=tool_call.name, status="ok", data={"deleted_id": args.reminder_id})

    if tool_call.name == "create_alarm":
        alarm = ZivaAlarm(
            user_id=user_id,
            label=args.label.strip(),
            time_of_day=args.time_of_day.strip(),
            days_of_week=list(args.days_of_week),
            is_enabled=True,
        )
        db.add(alarm)
        db.commit()
        db.refresh(alarm)
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"alarm": {"id": alarm.id, "label": alarm.label, "time_of_day": alarm.time_of_day, "is_enabled": alarm.is_enabled}},
        )

    if tool_call.name == "update_alarm":
        alarm = db.scalar(select(ZivaAlarm).where(ZivaAlarm.id == args.alarm_id, ZivaAlarm.user_id == user_id))
        if alarm is None:
            return ToolExecutionResult(tool_call_id=tool_call.id, name=tool_call.name, status="error", error="Alarm not found.")
        if args.time_of_day is not None:
            alarm.time_of_day = args.time_of_day.strip()
        if args.label is not None:
            alarm.label = args.label.strip()
        if args.is_enabled is not None:
            alarm.is_enabled = args.is_enabled
        db.commit()
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"alarm": {"id": alarm.id, "label": alarm.label, "time_of_day": alarm.time_of_day, "is_enabled": alarm.is_enabled}},
        )

    if tool_call.name == "create_timer":
        ends_at = datetime.now(UTC) + timedelta(seconds=int(args.duration_seconds))
        timer = ZivaTimer(
            user_id=user_id,
            label=args.label.strip(),
            duration_seconds=int(args.duration_seconds),
            ends_at=ends_at,
            status="running",
        )
        db.add(timer)
        db.commit()
        db.refresh(timer)
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"timer": {"id": timer.id, "label": timer.label, "duration_seconds": timer.duration_seconds, "ends_at": timer.ends_at.isoformat()}},
        )

    if tool_call.name == "create_task":
        task = ZivaTask(user_id=user_id, title=args.title.strip(), priority=args.priority, due_date=args.due_date)
        db.add(task)
        db.commit()
        db.refresh(task)
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"task": {"id": task.id, "title": task.title, "priority": task.priority, "is_completed": task.is_completed}},
        )

    if tool_call.name == "list_tasks":
        stmt = select(ZivaTask).where(ZivaTask.user_id == user_id)
        if not args.include_completed:
            stmt = stmt.where(ZivaTask.is_completed.is_(False))
        items = list(db.scalars(stmt.order_by(desc(ZivaTask.created_at)).limit(20)))
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"tasks": [{"id": t.id, "title": t.title, "priority": t.priority, "is_completed": t.is_completed} for t in items]},
        )

    if tool_call.name == "complete_task":
        task = db.scalar(select(ZivaTask).where(ZivaTask.id == args.task_id, ZivaTask.user_id == user_id))
        if task is None:
            return ToolExecutionResult(tool_call_id=tool_call.id, name=tool_call.name, status="error", error="Task not found.")
        task.is_completed = True
        db.commit()
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"task": {"id": task.id, "title": task.title, "is_completed": True}},
        )

    # ------------------------------------------------------------------
    # Conversation & Information Tools
    # ------------------------------------------------------------------
    if tool_call.name == "get_current_time":
        try:
            tz = ZoneInfo(args.timezone_name)
        except Exception:
            tz = ZoneInfo("Asia/Kolkata")
        now_dt = datetime.now(tz)
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={
                "iso": now_dt.isoformat(),
                "date": now_dt.strftime("%Y-%m-%d"),
                "time": now_dt.strftime("%H:%M:%S"),
                "weekday": now_dt.strftime("%A"),
                "timezone": str(tz),
            },
        )

    if tool_call.name == "get_conversation_context":
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data=context_summary_snapshot,
        )

    if tool_call.name == "set_response_language":
        pref = db.scalar(select(VoicePreference).where(VoicePreference.user_id == user_id))
        if pref is not None:
            pref.preferred_language = args.language_code
        session.preferred_language = args.language_code
        db.commit()
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"preferred_language": args.language_code},
        )

    if tool_call.name == "request_clarification":
        valid_ids = [did for did in args.candidate_device_ids if did in dev_map]
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="clarification_required",
            data={
                "question": args.question,
                "candidate_ids": valid_ids,
                "action_template": args.action_template,
            },
        )

    if tool_call.name == "get_weather":
        weather = await fetch_outdoor_weather()
        return ToolExecutionResult(tool_call_id=tool_call.id, name=tool_call.name, status="ok", data={"weather": weather})

    if tool_call.name == "perform_calculation":
        try:
            res_val = _safe_eval_math(args.expression)
            return ToolExecutionResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                status="ok",
                data={"expression": args.expression, "result": res_val},
            )
        except Exception as exc:
            return ToolExecutionResult(tool_call_id=tool_call.id, name=tool_call.name, status="error", error=str(exc))

    if tool_call.name == "convert_units":
        u_from = args.from_unit.strip().lower()
        u_to = args.to_unit.strip().lower()
        v = float(args.value)
        converted: float | None = None
        if u_from in {"c", "celsius"} and u_to in {"f", "fahrenheit"}:
            converted = round((v * 9.0 / 5.0) + 32.0, 2)
        elif u_from in {"f", "fahrenheit"} and u_to in {"c", "celsius"}:
            converted = round((v - 32.0) * 5.0 / 9.0, 2)
        elif u_from in {"c", "celsius"} and u_to in {"k", "kelvin"}:
            converted = round(v + 273.15, 2)
        elif u_from == "km" and u_to in {"mi", "miles"}:
            converted = round(v * 0.621371, 4)
        elif u_from in {"mi", "miles"} and u_to == "km":
            converted = round(v * 1.60934, 4)
        elif u_from == "kg" and u_to in {"lb", "lbs"}:
            converted = round(v * 2.20462, 4)
        elif u_from in {"lb", "lbs"} and u_to == "kg":
            converted = round(v * 0.453592, 4)
        elif u_from == "w" and u_to == "kw":
            converted = round(v / 1000.0, 4)
        elif u_from == "kw" and u_to == "w":
            converted = round(v * 1000.0, 4)
        if converted is None:
            return ToolExecutionResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                status="error",
                error=f"Unsupported conversion: {args.from_unit} -> {args.to_unit}",
            )
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={"value": v, "from_unit": u_from, "to_unit": u_to, "result": converted},
        )

    if tool_call.name == "translate_text":
        key = args.text.strip().lower().rstrip(".?!")
        entry = _PHRASE_LEXICON.get(key)
        if entry and args.target_language in entry:
            return ToolExecutionResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                status="ok",
                data={"translated_text": entry[args.target_language], "exact_match": True, "source": "phrase_lexicon"},
            )
        return ToolExecutionResult(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            status="ok",
            data={
                "source_text": args.text,
                "target_language": args.target_language,
                "exact_match": False,
                "source": "llm_direct_translation_preferred",
            },
        )

    return ToolExecutionResult(
        tool_call_id=tool_call.id,
        name=tool_call.name,
        status="blocked",
        error=f"Unhandled tool '{tool_call.name}'.",
    )
