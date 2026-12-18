"""Stage 4 Multilingual Smart Home Tool Router with Guardrails & Clarification."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AutomationRule, Device, Room, Sensor
from app.services.automation_engine import run_rule_manually

CONFIRM_WORDS = {"yes", "yeah", "yep", "confirm", "ok", "okay", "sure", "हाँ", "हां", "जी", "हो", "कर दो", "करा"}
CANCEL_WORDS = {"no", "nope", "cancel", "stop", "abort", "नहीं", "नाही", "नको", "रहने दो"}

DEVICE_TYPE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "light": ("light", "lights", "lamp", "bulb"),
    "ac": ("ac", "air conditioner", "aircon", "cooling"),
    "fan": ("fan", "fans"),
    "lock": ("lock", "door"),
    "camera": ("camera", "cam"),
    "plug": ("plug", "socket", "outlet"),
    "curtain": ("curtain", "curtains", "blinds"),
    "thermostat": ("thermostat",),
}

QUESTION_MARKERS = {"is", "are", "what", "which", "status", "check", "बताओ", "क्या", "कितना", "काय", "आहेत", "आहे", "kya", "kitna", "kay", "?"}


@dataclass(slots=True)
class ToolRouteOutcome:
    handled: bool
    intent: str
    proposed_actions: list[dict[str, Any]] = field(default_factory=list)
    reply_override: str | None = None
    resolved_context: dict[str, Any] = field(default_factory=dict)
    pending_confirmation: dict[str, Any] | None = None
    clear_pending_confirmation: bool = False
    pending_clarification: dict[str, Any] | None = None
    clear_pending_clarification: bool = False
    scene_triggered: str | None = None
    rule_executed: dict[str, Any] | None = None


def _localized_msg(lang: str, *, en: str, hi: str, mr: str, hien: str | None = None) -> str:
    if lang == "mr-IN" or lang == "mr-en":
        return mr
    if lang == "hi-IN":
        return hi
    if lang == "hi-en":
        return hien or hi
    return en


def _match_room(lower: str, tokens: set[str], rooms: list[Room]) -> Room | None:
    for room in rooms:
        r_name = room.name.lower()
        short_tokens = [w for w in r_name.split() if len(w) >= 4]
        if r_name in lower or any(st in tokens for st in short_tokens):
            return room
    return None


def _extract_parameters(lower: str, raw_lower: str) -> tuple[dict[str, Any], bool | None]:
    payload: dict[str, Any] = {}
    target_on: bool | None = None

    if any(w in lower for w in ("turn off", "switch off", "disable", "shut off")):
        target_on = False
        if "curtain" in lower or "blind" in lower:
            payload["position"] = 0
    elif any(w in lower for w in ("turn on", "switch on", "enable", "activate")):
        target_on = True
        if "curtain" in lower or "blind" in lower:
            payload["position"] = 100
    elif "close" in lower and ("curtain" in lower or "blind" in lower):
        target_on = False
        payload["position"] = 0
    elif "open" in lower and ("curtain" in lower or "blind" in lower):
        target_on = True
        payload["position"] = 100
    elif "unlock" in lower:
        target_on = False
    elif "lock" in lower and "status" not in lower and "?" not in raw_lower:
        target_on = True
    elif not _is_question(lower, raw_lower, set(re.findall(r"[\w\u0900-\u097F]+", lower))):
        if re.search(r"(?:^|\s)off(?=$|[\s,।?!.])", lower):
            target_on = False
        elif re.search(r"(?:^|\s)on(?=$|[\s,।?!.])", lower):
            target_on = True

    brightness_match = re.search(r"(\d{1,3})\s*%", lower)
    if brightness_match:
        val = max(1, min(100, int(brightness_match.group(1))))
        payload["brightness"] = val
        target_on = True

    temp_match = re.search(r"(\d{2})\s*(?:°?\s*c|deg|degree|degrees)\b", lower)
    if temp_match:
        val = max(16, min(30, int(temp_match.group(1))))
        payload["target_temp"] = val
        target_on = True

    speed_match = re.search(r"speed(?:\s+to)?\s*(?:speed\s*)?(1|2|3)\b", lower)
    if speed_match:
        payload["speed"] = int(speed_match.group(1))
        target_on = True
    elif "fan" in lower or "speed" in lower:
        if any(w in lower for w in ("high", "fast", "full")):
            payload["speed"] = 3
            target_on = True
        elif "medium" in lower:
            payload["speed"] = 2
            target_on = True
        elif any(w in lower for w in ("low", "slow")):
            payload["speed"] = 1
            target_on = True

    if "eco" in lower:
        payload["mode"] = "eco"
    if "decrease" in lower and "ac" in lower:
        payload.setdefault("target_temp", 22)
        target_on = True

    return payload, target_on


def _is_question(lower: str, raw_text: str, tokens: set[str]) -> bool:
    if "?" in raw_text:
        return True
    if lower.startswith(("is ", "are ", "what ", "which ", "how ")):
        return True
    return bool(tokens & {"क्या", "कितना", "काय", "आहेत", "बताओ", "which"})


async def route_smart_home_tools(
    db: Session,
    *,
    user_id: int,
    raw_utterance: str,
    normalized_utterance: str,
    response_language: str,
    context_state: dict[str, Any],
    resolved_context: dict[str, Any],
    rooms: list[Room],
    devices: list[Device],
    mqtt_publisher: Any | None = None,
) -> ToolRouteOutcome:
    """Resolve Stage 4 parameterized controls, batch actions, scenes, rules, and status queries."""
    lower = normalized_utterance.lower().strip()
    raw_lower = raw_utterance.lower().strip()
    tokens = set(re.findall(r"[\w\u0900-\u097F]+", lower))
    raw_tokens = set(re.findall(r"[\w\u0900-\u097F]+", raw_lower))

    room_map = {r.id: r for r in rooms}
    room_ids = list(room_map.keys())
    sensors = list(db.scalars(select(Sensor).where(Sensor.room_id.in_(room_ids)))) if room_ids else []
    rules = list(db.scalars(select(AutomationRule).where(AutomationRule.user_id == user_id)))

    # ------------------------------------------------------------------
    # 1. Pending High-Impact Confirmation Follow-up
    # ------------------------------------------------------------------
    pending_conf = context_state.get("pending_confirmation")
    if isinstance(pending_conf, dict) and pending_conf.get("actions"):
        if tokens & CONFIRM_WORDS or raw_tokens & CONFIRM_WORDS:
            actions = list(pending_conf["actions"])
            return ToolRouteOutcome(
                handled=True,
                intent="batch_control_confirmed",
                proposed_actions=actions,
                resolved_context={**resolved_context, "confirmation": "accepted"},
                clear_pending_confirmation=True,
            )
        if tokens & CANCEL_WORDS or raw_tokens & CANCEL_WORDS:
            return ToolRouteOutcome(
                handled=True,
                intent="batch_control_cancelled",
                reply_override=_localized_msg(
                    response_language,
                    en="Okay, cancelled that action.",
                    hi="ठीक है, वह कार्रवाई रद्द कर दी गई है।",
                    mr="ठीक आहे, ती कृती रद्द केली आहे.",
                    hien="Okay, action cancel kar diya.",
                ),
                resolved_context={**resolved_context, "confirmation": "cancelled"},
                clear_pending_confirmation=True,
            )

    # ------------------------------------------------------------------
    # 2. Pending Ambiguity Clarification Follow-up
    # ------------------------------------------------------------------
    pending_clar = context_state.get("pending_clarification")
    if isinstance(pending_clar, dict) and pending_clar.get("candidate_ids"):
        cand_ids = set(int(x) for x in pending_clar["candidate_ids"])
        matched_room = _match_room(lower, tokens, rooms)
        matched_devs = [
            d
            for d in devices
            if d.id in cand_ids
            and (
                (matched_room is not None and d.room_id == matched_room.id)
                or d.name.lower() in lower
            )
        ]
        if matched_devs:
            target = matched_devs[0]
            act_tpl = dict(pending_clar.get("action_template") or {})
            return ToolRouteOutcome(
                handled=True,
                intent="device_control",
                proposed_actions=[
                    {
                        "device_id": target.id,
                        "is_on": bool(act_tpl.get("is_on", True)),
                        "state_payload": dict(act_tpl.get("state_payload") or {}),
                    }
                ],
                resolved_context={
                    **resolved_context,
                    "coreference_type": "clarification_resolved",
                    "resolved_device_id": target.id,
                    "resolved_device_name": target.name,
                },
                clear_pending_clarification=True,
            )

    # ------------------------------------------------------------------
    # 3. Automation Rule Queries & Triggers
    # ------------------------------------------------------------------
    if any(w in lower for w in ("automation", "rule", "rules", "नियम")):
        if _is_question(lower, raw_utterance, tokens) or "list" in lower:
            if not rules:
                reply = _localized_msg(
                    response_language,
                    en="You have no automation rules configured yet.",
                    hi="अभी कोई ऑटोमेशन नियम सेट नहीं है।",
                    mr="सध्या कोणतेही ऑटोमेशन नियम नाहीत.",
                )
            else:
                summary = ", ".join(
                    f"{r.name} ({'enabled' if r.is_enabled else 'paused'})" for r in rules
                )
                reply = _localized_msg(
                    response_language,
                    en=f"Your automation rules: {summary}.",
                    hi=f"आपके ऑटोमेशन नियम: {summary}।",
                    mr=f"तुमचे ऑटोमेशन नियम: {summary}.",
                )
            return ToolRouteOutcome(handled=True, intent="automation_query", reply_override=reply)

        matched_rule = next(
            (r for r in rules if r.name.lower() in raw_lower or r.name.lower() in lower),
            None,
        )
        if matched_rule is not None:
            if any(w in lower for w in ("turn off", "disable", "pause")):
                matched_rule.is_enabled = False
                db.commit()
                reply = _localized_msg(
                    response_language,
                    en=f"Disabled automation rule '{matched_rule.name}'.",
                    hi=f"ऑटोमेशन नियम '{matched_rule.name}' बंद कर दिया है।",
                    mr=f"ऑटोमेशन नियम '{matched_rule.name}' बंद केला आहे.",
                )
                return ToolRouteOutcome(
                    handled=True,
                    intent="automation_toggle",
                    reply_override=reply,
                    rule_executed={"rule_id": matched_rule.id, "rule_name": matched_rule.name, "is_enabled": False},
                )
            if any(w in lower for w in ("turn on", "enable")):
                matched_rule.is_enabled = True
                db.commit()
                reply = _localized_msg(
                    response_language,
                    en=f"Enabled automation rule '{matched_rule.name}'.",
                    hi=f"ऑटोमेशन नियम '{matched_rule.name}' चालू कर दिया है।",
                    mr=f"ऑटोमेशन नियम '{matched_rule.name}' चालू केला आहे.",
                )
                return ToolRouteOutcome(
                    handled=True,
                    intent="automation_toggle",
                    reply_override=reply,
                    rule_executed={"rule_id": matched_rule.id, "rule_name": matched_rule.name, "is_enabled": True},
                )
            exec_res = await run_rule_manually(db, matched_rule, mqtt_publisher=mqtt_publisher)
            reply = _localized_msg(
                response_language,
                en=f"Executed automation rule '{matched_rule.name}' ({exec_res.status}).",
                hi=f"ऑटोमेशन नियम '{matched_rule.name}' चला दिया है ({exec_res.status})।",
                mr=f"ऑटोमेशन नियम '{matched_rule.name}' चालवला आहे ({exec_res.status}).",
            )
            return ToolRouteOutcome(
                handled=True,
                intent="automation_run",
                reply_override=reply,
                rule_executed={"rule_id": matched_rule.id, "rule_name": matched_rule.name, "status": exec_res.status},
            )

    # ------------------------------------------------------------------
    # 4. Scene Activation (Movie Night, Good Night / Sleep, Away, Morning)
    # ------------------------------------------------------------------
    scene_actions: list[dict[str, Any]] = []
    scene_label: str | None = None
    if "movie" in lower:
        scene_label = "Movie Night"
        for d in devices:
            if not d.is_online:
                continue
            if d.device_type == "light":
                scene_actions.append({"device_id": d.id, "is_on": True, "state_payload": {"brightness": 20}})
            elif d.device_type == "curtain":
                scene_actions.append({"device_id": d.id, "is_on": False, "state_payload": {"position": 0}})
            elif d.device_type == "ac":
                scene_actions.append({"device_id": d.id, "is_on": True, "state_payload": {"mode": "cool", "target_temp": 22}})
    elif any(w in lower for w in ("good night", "night mode", "sleep", "night")):
        if "light" not in lower and "fan" not in lower and "ac" not in lower:
            scene_label = "Good Night"
            for d in devices:
                if not d.is_online:
                    continue
                if d.device_type in {"light", "plug", "fan"}:
                    scene_actions.append({"device_id": d.id, "is_on": False, "state_payload": {}})
                elif d.device_type == "lock":
                    scene_actions.append({"device_id": d.id, "is_on": True, "state_payload": {"locked": True}})
                elif d.device_type == "ac":
                    scene_actions.append({"device_id": d.id, "is_on": True, "state_payload": {"mode": "eco", "target_temp": 23}})
    elif any(w in lower for w in ("away", "leaving home", "leave home")):
        scene_label = "Away Mode"
        for d in devices:
            if not d.is_online:
                continue
            if d.device_type in {"light", "ac", "fan", "plug"}:
                scene_actions.append({"device_id": d.id, "is_on": False, "state_payload": {}})
            elif d.device_type == "lock":
                scene_actions.append({"device_id": d.id, "is_on": True, "state_payload": {"locked": True}})
            elif d.device_type == "camera":
                scene_actions.append({"device_id": d.id, "is_on": True, "state_payload": {"armed": True}})
    elif "morning" in lower:
        scene_label = "Morning Wakeup"
        for d in devices:
            if not d.is_online:
                continue
            if d.device_type == "curtain":
                scene_actions.append({"device_id": d.id, "is_on": True, "state_payload": {"position": 100}})
            elif d.device_type == "light":
                scene_actions.append({"device_id": d.id, "is_on": True, "state_payload": {"brightness": 75}})

    if scene_label:
        reply = _localized_msg(
            response_language,
            en=f"Activated {scene_label} scene across {len(scene_actions)} device(s).",
            hi=f"{scene_label} सीन चालू कर दिया है ({len(scene_actions)} डिवाइस अपडेट किए गए)।",
            mr=f"{scene_label} सीन चालू केला आहे ({len(scene_actions)} उपकरणे अपडेट केली).",
            hien=f"{scene_label} mode activate kar diya ({len(scene_actions)} devices updated).",
        )
        return ToolRouteOutcome(
            handled=True,
            intent="scene_plan",
            proposed_actions=scene_actions,
            reply_override=reply,
            resolved_context={**resolved_context, "scene_name": scene_label},
            scene_triggered=scene_label,
        )

    # ------------------------------------------------------------------
    # 5. Read-Only Device & Sensor Telemetry Status Queries
    # ------------------------------------------------------------------
    matched_room = _match_room(lower, tokens, rooms)
    matched_rooms_scope: list[Room] | None = None
    if matched_room is None:
        if "downstairs" in tokens:
            matched_rooms_scope = [
                r for r in rooms if any(f in (r.floor or "").lower() for f in ("ground", "0", "downstairs"))
            ]
        elif "upstairs" in tokens:
            matched_rooms_scope = [
                r for r in rooms if any(f in (r.floor or "").lower() for f in ("first", "second", "1", "2", "upstairs", "upper"))
            ]
    matched_types = {
        dtype
        for dtype, kws in DEVICE_TYPE_KEYWORDS.items()
        if any(re.search(rf"\b{re.escape(kw)}\b", lower) for kw in kws)
    }

    # Guard against immediate mutation for delayed schedules or reminders
    is_future_or_reminder = bool(
        re.search(r"\b(?:after\s+\d+\s*(?:min|minute|minutes|hr|hour|hours)|in\s+\d+\s*(?:min|minute|minutes|hr|hour|hours)|aadhe\s+ghante|ghante\s+baad|baad|baje|remind\s+me|at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm))\b", lower)
        or any(k in raw_lower for k in ("याद दिला", "आठवण", "नंतर", "बजे", "मिनट बाद", "घंटे बाद"))
    )
    if is_future_or_reminder:
        return ToolRouteOutcome(
            handled=True,
            intent="schedule_or_reminder",
            reply_override=_localized_msg(
                response_language,
                en="Scheduled/reminder intent recognized. Use Ziva's scheduler or reminder endpoint to persist timed execution without changing devices right now.",
                hi="शेड्यूल/रिमाइंडर अनुरोध पहचाना गया है — अभी तुरंत डिवाइस नहीं बदला गया है।",
                mr="वेळापत्रक/आठवण विनंती ओळखली आहे — आत्ताच डिव्हाइस बदलले नाही.",
            ),
            resolved_context={**resolved_context, "deferred_schedule": True},
        )

    # Unsupported device type guard (e.g. TV / fridge when none is paired)
    if not matched_types and any(re.search(rf"\b{w}\b", lower) for w in ("tv", "television", "fridge", "refrigerator", "washing machine")):
        has_named = any(d.name.lower() in lower for d in devices)
        if not has_named:
            return ToolRouteOutcome(
                handled=True,
                intent="unsupported_device",
                reply_override=_localized_msg(
                    response_language,
                    en="That device type is not paired or supported in your Ziva home yet.",
                    hi="यह डिवाइस प्रकार अभी आपके ज़ीवा होम में पेयर या समर्थित नहीं है।",
                    mr="हा डिव्हाइस प्रकार सध्या तुमच्या झिवा होममध्ये जोडलेला नाही.",
                ),
                resolved_context={**resolved_context, "unsupported_device": True},
            )

    if _is_question(lower, raw_utterance, tokens) and not any(
        w in lower for w in ("weather", "rain", "outside")
    ):
        # 5a. Sensor telemetry query (temperature, humidity, lux, smoke, power)
        sensor_type_asked: str | None = None
        if "temperature" in lower or "temp" in lower:
            sensor_type_asked = "temperature"
        elif "humidity" in lower:
            sensor_type_asked = "humidity"
        elif "lux" in lower or "brightness" in lower:
            sensor_type_asked = "light_lux"
        elif "smoke" in lower or "gas" in lower:
            sensor_type_asked = "smoke"
        elif "power" in lower or "watt" in lower:
            sensor_type_asked = "power"

        if sensor_type_asked is not None:
            cand_sensors = [
                s
                for s in sensors
                if s.sensor_type == sensor_type_asked
                and (matched_room is None or s.room_id == matched_room.id)
            ]
            if cand_sensors:
                parts_en, parts_hi, parts_mr = [], [], []
                for s in cand_sensors:
                    r_name = room_map[s.room_id].name if s.room_id in room_map else "Home"
                    parts_en.append(f"{r_name}: {s.current_value} {s.unit}")
                    parts_hi.append(f"{r_name}: {s.current_value} {s.unit}")
                    parts_mr.append(f"{r_name}: {s.current_value} {s.unit}")
                joined = ", ".join(parts_en)
                reply = _localized_msg(
                    response_language,
                    en=f"Current {sensor_type_asked} reading — {joined}.",
                    hi=f"अभी {sensor_type_asked} रीडिंग — {joined} है।",
                    mr=f"सध्याचे {sensor_type_asked} तापमान/रीडिंग — {joined} आहे.",
                    hien=f"Abhi {sensor_type_asked} — {joined} hai.",
                )
                return ToolRouteOutcome(
                    handled=True,
                    intent="sensor_query",
                    reply_override=reply,
                    resolved_context={
                        **resolved_context,
                        "sensor_type": sensor_type_asked,
                        "readings": [{"sensor": s.name, "value": s.current_value, "unit": s.unit} for s in cand_sensors],
                    },
                )

        # 5b. Device state query ("is the bedroom fan on?", "कोणते दिवे चालू आहेत?")
        if matched_types or "which" in lower:
            target_devs = [
                d
                for d in devices
                if (not matched_types or d.device_type in matched_types)
                and (matched_room is None or d.room_id == matched_room.id)
            ]
            if "which" in lower or "are on" in lower:
                active_devs = [d for d in target_devs if d.is_on]
                if not active_devs:
                    reply = _localized_msg(
                        response_language,
                        en="None of those devices are currently ON.",
                        hi="अभी इनमें से कोई भी डिवाइस चालू नहीं है।",
                        mr="सध्या यापैकी कोणतेही उपकरण चालू नाही.",
                    )
                else:
                    names = ", ".join(d.name for d in active_devs)
                    reply = _localized_msg(
                        response_language,
                        en=f"Currently ON: {names}.",
                        hi=f"अभी चालू हैं: {names}।",
                        mr=f"सध्या चालू आहेत: {names}.",
                    )
                return ToolRouteOutcome(handled=True, intent="status_query", reply_override=reply)

            if target_devs:
                dev = target_devs[0]
                state_str_en = "ON" if dev.is_on else "OFF"
                state_str_hi = "चालू" if dev.is_on else "बंद"
                state_str_mr = "चालू" if dev.is_on else "बंद"
                reply = _localized_msg(
                    response_language,
                    en=f"{dev.name} is currently {state_str_en}.",
                    hi=f"{dev.name} अभी {state_str_hi} है।",
                    mr=f"{dev.name} सध्या {state_str_mr} आहे.",
                    hien=f"{dev.name} abhi {state_str_en} hai.",
                )
                return ToolRouteOutcome(handled=True, intent="status_query", reply_override=reply)

    # ------------------------------------------------------------------
    # 6. Granular Parameter Control, Batch Actions & Guardrails
    # ------------------------------------------------------------------
    state_payload, target_on = _extract_parameters(lower, raw_lower)
    is_batch = bool(tokens & {"all", "every", "everything"})

    # Infer device type from parameter if omitted ("dim to 30%" -> light, "24 degrees" -> ac)
    if not matched_types:
        if "brightness" in state_payload:
            matched_types.add("light")
        elif "target_temp" in state_payload:
            matched_types.add("ac")
        elif "speed" in state_payload:
            matched_types.add("fan")

    # 6a. High-Impact Whole-Home Batch Guardrail ("turn off everything", "all devices off")
    if is_batch and not matched_types and target_on is not None:
        all_targets = [
            d for d in devices if d.is_online and (matched_room is None or d.room_id == matched_room.id)
        ]
        actions = [
            {
                "device_id": d.id,
                "is_on": target_on,
                "state_payload": (
                    {"locked": bool(target_on)}
                    if d.device_type == "lock"
                    else ({"armed": bool(target_on)} if d.device_type in {"alarm", "camera"} else {})
                ),
            }
            for d in all_targets
        ]
        has_sensitive_disable = target_on is False and any(
            d.device_type in {"lock", "alarm", "camera"} for d in all_targets
        )
        if actions and (matched_room is None or has_sensitive_disable):
            reply = _localized_msg(
                response_language,
                en=f"This will affect {len(actions)} online devices (including sensitive security devices). Reply 'yes' to confirm.",
                hi=f"इससे {len(actions)} ऑनलाइन डिवाइस (सुरक्षा उपकरण सहित) प्रभावित होंगे। पुष्टि करने के लिए 'हाँ' कहें।",
                mr=f"यामुळे {len(actions)} उपकरणांवर (सुरक्षा उपकरणासह) परिणाम होईल. खात्री करण्यासाठी 'हो' म्हणा.",
                hien=f"Isse {len(actions)} devices affect honge (security devices sahit). Confirm karne ke liye 'yes' bolein.",
            )
            return ToolRouteOutcome(
                handled=True,
                intent="confirmation_required",
                reply_override=reply,
                resolved_context={**resolved_context, "requires_confirmation": True, "candidate_count": len(actions)},
                pending_confirmation={"actions": actions},
            )
        return ToolRouteOutcome(
            handled=True,
            intent="batch_control",
            proposed_actions=actions,
            resolved_context={**resolved_context, "batch": True, "count": len(actions)},
        )

    # 6b. Category Batch ("turn off all lights", "सगळे दिवे बंद कर", "all lights in living room", "every light downstairs")
    if is_batch and matched_types and (target_on is not None or state_payload):
        scoped_room_ids = (
            {matched_room.id}
            if matched_room is not None
            else ({r.id for r in matched_rooms_scope} if matched_rooms_scope is not None else None)
        )
        batch_devs = [
            d
            for d in devices
            if d.is_online
            and d.device_type in matched_types
            and (scoped_room_ids is None or d.room_id in scoped_room_ids)
        ]
        if batch_devs:
            next_on = True if target_on is None else target_on
            actions = [
                {
                    "device_id": d.id,
                    "is_on": next_on,
                    "state_payload": (
                        {**dict(state_payload), "locked": bool(next_on)}
                        if d.device_type == "lock"
                        else (
                            {**dict(state_payload), "armed": bool(next_on)}
                            if d.device_type in {"alarm", "camera"}
                            else dict(state_payload)
                        )
                    ),
                }
                for d in batch_devs
            ]
            if next_on is False and any(
                d.device_type in {"lock", "alarm", "camera"} for d in batch_devs
            ):
                reply = _localized_msg(
                    response_language,
                    en=f"Disabling/unlocking {len(batch_devs)} security device(s) is a sensitive action. Reply 'yes' to confirm.",
                    hi=f"{len(batch_devs)} सुरक्षा डिवाइस बंद/अनलॉक करना संवेदनशील कार्रवाई है। पुष्टि करने के लिए 'हाँ' कहें।",
                    mr=f"{len(batch_devs)} सुरक्षा उपकरणे बंद/अनलॉक करणे संवेदनशील कृती आहे. खात्री करण्यासाठी 'हो' म्हणा.",
                )
                return ToolRouteOutcome(
                    handled=True,
                    intent="confirmation_required",
                    reply_override=reply,
                    resolved_context={**resolved_context, "requires_confirmation": True},
                    pending_confirmation={"actions": actions},
                )
            return ToolRouteOutcome(
                handled=True,
                intent="batch_control",
                proposed_actions=actions,
                resolved_context={**resolved_context, "batch": True, "count": len(actions)},
            )

    # 6c. Single-Target Parameterized / Ambiguity Check
    has_pronoun_ref = bool(tokens & {"it", "that", "isko", "use"})
    if has_pronoun_ref and context_state.get("last_device_id") and (target_on is not None or state_payload):
        ref_dev = next((d for d in devices if d.id == int(context_state["last_device_id"]) and d.is_online), None)
        if ref_dev is not None:
            next_on = True if target_on is None else target_on
            return ToolRouteOutcome(
                handled=True,
                intent="device_control",
                proposed_actions=[
                    {
                        "device_id": ref_dev.id,
                        "is_on": next_on,
                        "state_payload": dict(state_payload),
                    }
                ],
                resolved_context={
                    **resolved_context,
                    "coreference_type": "pronoun_last_device",
                    "resolved_device_id": ref_dev.id,
                    "resolved_device_name": ref_dev.name,
                },
            )

    if matched_types and (target_on is not None or state_payload):
        # Skip ambiguity check if pronoun or room carry-over already resolved context
        scoped_room_id = (
            matched_room.id
            if matched_room is not None
            else resolved_context.get("resolved_room_id")
        )
        candidates = [
            d
            for d in devices
            if d.is_online
            and d.device_type in matched_types
            and (scoped_room_id is None or d.room_id == int(scoped_room_id))
        ]
        # Ambiguity guardrail: multiple devices across multiple rooms when user didn't specify a room
        if scoped_room_id is None and len(candidates) > 1:
            names = ", ".join(d.name for d in candidates)
            next_on = True if target_on is None else target_on
            reply = _localized_msg(
                response_language,
                en=f"Multiple matching devices found ({names}). Which room did you mean?",
                hi=f"एक से ज़्यादा डिवाइस मिले ({names})। आप किस कमरे की बात कर रहे हैं?",
                mr=f"एकापेक्षा जास्त उपकरणे आढळली ({names}). तुम्हाला कोणती खोली हवी आहे?",
                hien=f"Multiple devices mile ({names}). Aap kaunse room ki baat kar rahe hain?",
            )
            return ToolRouteOutcome(
                handled=True,
                intent="clarification_required",
                reply_override=reply,
                resolved_context={**resolved_context, "needs_clarification": True, "candidate_ids": [d.id for d in candidates]},
                pending_clarification={
                    "candidate_ids": [d.id for d in candidates],
                    "action_template": {"is_on": next_on, "state_payload": dict(state_payload)},
                },
            )

        if len(candidates) >= 1:
            dev = candidates[0]
            next_on = True if target_on is None else target_on
            # Security guardrail on sensitive devices (lock/alarm/camera) without explicit confirmation
            if dev.device_type in {"lock", "alarm", "camera"} and next_on is False:
                act_payload = {"locked": False} if dev.device_type == "lock" else {"armed": False}
                act = {"device_id": dev.id, "is_on": False, "state_payload": act_payload}
                reply = _localized_msg(
                    response_language,
                    en=f"Unlocking/disabling {dev.name} is a sensitive action. Reply 'yes' to confirm.",
                    hi=f"{dev.name} को बंद/अनलॉक करना संवेदनशील कार्रवाई है। पुष्टि करने के लिए 'हाँ' कहें।",
                    mr=f"{dev.name} बंद/अनलॉक करणे संवेदनशील कृती आहे. खात्री करण्यासाठी 'हो' म्हणा.",
                )
                return ToolRouteOutcome(
                    handled=True,
                    intent="confirmation_required",
                    reply_override=reply,
                    resolved_context={**resolved_context, "requires_confirmation": True},
                    pending_confirmation={"actions": [act]},
                )

            return ToolRouteOutcome(
                handled=True,
                intent="device_control",
                proposed_actions=[
                    {
                        "device_id": dev.id,
                        "is_on": next_on,
                        "state_payload": dict(state_payload),
                    }
                ],
                resolved_context={
                    **resolved_context,
                    "parameters": dict(state_payload),
                    "resolved_device_id": dev.id,
                    "resolved_device_name": dev.name,
                },
            )

        if matched_room is not None:
            dtype_label = ", ".join(sorted(matched_types))
            return ToolRouteOutcome(
                handled=True,
                intent="device_not_found",
                proposed_actions=[],
                reply_override=_localized_msg(
                    response_language,
                    en=f"No online {dtype_label} device is configured in {matched_room.name}.",
                    hi=f"{matched_room.name} में कोई ऑनलाइन {dtype_label} डिवाइस उपलब्ध नहीं है।",
                    mr=f"{matched_room.name} मध्ये कोणतेही ऑनलाइन {dtype_label} उपकरण उपलब्ध नाही.",
                ),
                resolved_context={**resolved_context, "device_not_found": True, "room_id": matched_room.id},
            )

    return ToolRouteOutcome(handled=False, intent="unhandled", resolved_context=resolved_context)
