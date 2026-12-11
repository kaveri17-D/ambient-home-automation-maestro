"""LangGraph Multi-Agent Maestro Orchestrator covering all 8 documented agents."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.agents.insights import compute_energy_insights, compute_safety_status
from app.agents.weather_tool import fetch_outdoor_weather
from app.core.config import get_settings
from app.models import AgentInteraction, Device, Room, Sensor
from app.services.device_service import control_device
from app.services.notification_service import create_notification

logger = logging.getLogger("ambient.agents")


class MaestroState(TypedDict, total=False):
    user_id: int
    command_text: str
    input_mode: str
    intent: str
    agents_invoked: list[str]
    memory_context: list[str]
    weather_context: dict[str, Any]
    rooms_snapshot: list[dict[str, Any]]
    devices_snapshot: list[dict[str, Any]]
    sensors_snapshot: list[dict[str, Any]]
    proposed_actions: list[dict[str, Any]]
    plan_summary: str
    safety_report: dict[str, Any]
    energy_report: dict[str, Any]
    actions_executed: list[dict[str, Any]]
    response_text: str
    used_llm: bool
    blocked_reasons: list[str]


def _deterministic_intent(text: str) -> str:
    lower = text.lower()
    if any(w in lower for w in ("energy", "power", "watt", "save electricity", "eco")):
        return "energy_audit"
    if any(w in lower for w in ("safety", "smoke", "gas", "security", "lock status", "alert")):
        return "safety_check"
    if any(w in lower for w in ("weather", "outside", "forecast", "rain")):
        return "weather_query"
    if any(w in lower for w in ("movie", "night", "leave", "leaving", "away", "sleep", "morning")):
        return "scene_plan"
    if any(w in lower for w in ("turn on", "turn off", "switch", "set ", "dim", "lock", "unlock", "open", "close", "cool", "warm")):
        return "device_control"
    return "status_query"


def _deterministic_plan(
    text: str,
    intent: str,
    rooms: list[dict[str, Any]],
    devices: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], str]:
    lower = text.lower()
    actions: list[dict[str, Any]] = []

    if intent == "scene_plan":
        if "movie" in lower:
            for d in devices:
                if d["device_type"] == "light":
                    actions.append({"device_id": d["id"], "is_on": True, "state_payload": {"brightness": 20}})
                elif d["device_type"] == "curtain":
                    actions.append({"device_id": d["id"], "is_on": False, "state_payload": {"position": 0}})
                elif d["device_type"] == "ac":
                    actions.append({"device_id": d["id"], "is_on": True, "state_payload": {"mode": "cool", "target_temp": 22}})
            return actions, "Movie Night scene: dimmed lights to 20%, closed curtains, set AC to 22°C."

        if any(w in lower for w in ("night", "sleep", "bed")):
            for d in devices:
                if d["device_type"] in {"light", "plug", "fan"}:
                    actions.append({"device_id": d["id"], "is_on": False, "state_payload": {}})
                elif d["device_type"] == "lock":
                    actions.append({"device_id": d["id"], "is_on": True, "state_payload": {"locked": True}})
                elif d["device_type"] == "ac":
                    actions.append({"device_id": d["id"], "is_on": True, "state_payload": {"mode": "eco", "target_temp": 23}})
            return actions, "Good Night scene: turned off lights/plugs, engaged smart locks, set AC to eco 23°C."

        if any(w in lower for w in ("leave", "leaving", "away")):
            for d in devices:
                if d["device_type"] in {"light", "ac", "fan", "plug"}:
                    actions.append({"device_id": d["id"], "is_on": False, "state_payload": {}})
                elif d["device_type"] == "lock":
                    actions.append({"device_id": d["id"], "is_on": True, "state_payload": {"locked": True}})
                elif d["device_type"] == "camera":
                    actions.append({"device_id": d["id"], "is_on": True, "state_payload": {"armed": True}})
            return actions, "Away Mode: powered down non-essential appliances, locked doors, armed cameras."

        if "morning" in lower:
            for d in devices:
                if d["device_type"] == "curtain":
                    actions.append({"device_id": d["id"], "is_on": True, "state_payload": {"position": 100}})
                elif d["device_type"] == "light":
                    actions.append({"device_id": d["id"], "is_on": True, "state_payload": {"brightness": 75}})
            return actions, "Morning Wakeup scene: opened curtains and brought lights to 75%."

    if intent not in {"device_control", "scene_plan"}:
        return [], ""

    # Match room & device keywords
    matched_room_ids = {r["id"] for r in rooms if r["name"].lower() in lower}
    target_on: bool | None = None
    if any(w in lower for w in ("turn off", "switch off", "disable", "stop", "shut")):
        target_on = False
    elif any(w in lower for w in ("turn on", "switch on", "enable", "start", "activate", "lock")):
        target_on = True
    if "unlock" in lower:
        target_on = False

    brightness_match = re.search(r"(\d{1,3})\s*%", lower)
    temp_match = re.search(r"(\d{2})\s*(?:c|°c|deg|degree)", lower)

    type_keywords = {
        "light": ("light", "lights", "lamp", "bulb"),
        "ac": ("ac", "air conditioner", "aircon", "cooling", "climate"),
        "fan": ("fan", "fans"),
        "lock": ("lock", "door"),
        "camera": ("camera", "cam"),
        "plug": ("plug", "socket", "outlet"),
        "curtain": ("curtain", "curtains", "blinds"),
        "thermostat": ("thermostat",),
    }
    matched_types = {
        dtype
        for dtype, kws in type_keywords.items()
        if any(re.search(rf"\b{re.escape(kw)}\b", lower) for kw in kws)
    }

    for dev in devices:
        room_ok = not matched_room_ids or dev["room_id"] in matched_room_ids
        name_ok = dev["name"].lower() in lower
        type_ok = dev["device_type"] in matched_types
        if not (name_ok or (room_ok and type_ok)):
            continue
        payload: dict[str, Any] = {}
        next_on = target_on if target_on is not None else True
        if brightness_match and dev["device_type"] == "light":
            val = max(1, min(100, int(brightness_match.group(1))))
            payload["brightness"] = val
            next_on = True
        if temp_match and dev["device_type"] in {"ac", "thermostat"}:
            val = max(16, min(30, int(temp_match.group(1))))
            payload["target_temp"] = val
            next_on = True
        actions.append({"device_id": dev["id"], "is_on": next_on, "state_payload": payload})

    if actions:
        summary = f"Planned {len(actions)} device action(s) from natural-language command."
    else:
        summary = "No direct device state mutations required; compiled informational status."
    return actions, summary


async def run_maestro_command(
    db: Session,
    *,
    user_id: int,
    command_text: str,
    input_mode: str = "text",
    mqtt_publisher: Any | None = None,
) -> AgentInteraction:
    """Execute the 8-agent LangGraph pipeline and persist the interaction trace."""
    t0 = time.perf_counter()

    rooms = list(db.scalars(select(Room).where(Room.user_id == user_id)))
    room_ids = [r.id for r in rooms]
    devices = list(db.scalars(select(Device).where(Device.room_id.in_(room_ids)))) if room_ids else []
    sensors = list(db.scalars(select(Sensor).where(Sensor.room_id.in_(room_ids)))) if room_ids else []

    rooms_snapshot = [
        {"id": r.id, "name": r.name, "is_occupied": r.is_occupied, "target_temp": r.target_temperature}
        for r in rooms
    ]
    devices_snapshot = [
        {
            "id": d.id,
            "room_id": d.room_id,
            "name": d.name,
            "device_type": d.device_type,
            "is_on": d.is_on,
            "is_online": d.is_online,
            "power_watts": d.power_watts,
            "state_payload": d.state_payload,
        }
        for d in devices
    ]
    sensors_snapshot = [
        {
            "id": s.id,
            "room_id": s.room_id,
            "name": s.name,
            "sensor_type": s.sensor_type,
            "value": s.current_value,
            "unit": s.unit,
        }
        for s in sensors
    ]

    async def supervisor_node(state: MaestroState) -> MaestroState:
        agents = list(state.get("agents_invoked") or [])
        agents.append("SupervisorAgent")
        intent = _deterministic_intent(state["command_text"])
        return {"intent": intent, "agents_invoked": agents, "used_llm": False}

    async def memory_node(state: MaestroState) -> MaestroState:
        agents = list(state.get("agents_invoked") or [])
        agents.append("MemoryAgent")
        recent = list(
            db.scalars(
                select(AgentInteraction)
                .where(AgentInteraction.user_id == user_id)
                .order_by(desc(AgentInteraction.created_at))
                .limit(3)
            )
        )
        memory_ctx = [f"{m.command_text} -> {m.intent}" for m in recent]
        return {"memory_context": memory_ctx, "agents_invoked": agents}

    async def weather_node(state: MaestroState) -> MaestroState:
        agents = list(state.get("agents_invoked") or [])
        agents.append("WeatherAgent")
        weather = await fetch_outdoor_weather()
        return {"weather_context": weather, "agents_invoked": agents}

    async def planner_node(state: MaestroState) -> MaestroState:
        agents = list(state.get("agents_invoked") or [])
        agents.append("PlannerAgent")
        intent = state.get("intent", "general")

        if intent in {"device_control", "scene_plan"}:
            from app.ai.provider_factory import ProviderManager
            from app.ai.schemas import LLMMessage

            provider_mgr = ProviderManager(get_settings())
            if provider_mgr.get_llm_candidates(operating_mode="hybrid"):
                try:
                    system_prompt = (
                        "You are the PlannerAgent for Ambient Home Automation Maestro. "
                        "Given the user command, available rooms, and devices, output STRICT JSON: "
                        '{"summary": "...", "actions": [{"device_id": int, "is_on": bool, "state_payload": {}}]}. '
                        "Only use existing device_id integers from the provided list."
                    )
                    user_msg = json.dumps(
                        {
                            "command": state["command_text"],
                            "rooms": state["rooms_snapshot"],
                            "devices": state["devices_snapshot"],
                            "weather": state.get("weather_context", {}),
                        }
                    )
                    ai_res, _ = await provider_mgr.call_first_available_llm(
                        user_id=user_id,
                        messages=[
                            LLMMessage(role="system", content=system_prompt),
                            LLMMessage(role="user", content=user_msg),
                        ],
                        tools=[],
                        operating_mode="hybrid",
                        temperature=0.1,
                    )
                    if ai_res is not None:
                        json_match = re.search(r"\{.*\}", ai_res.reply_text, re.DOTALL)
                        if json_match:
                            parsed = json.loads(json_match.group(0))
                            proposed = parsed.get("actions", [])
                            summary = str(
                                parsed.get("summary", f"AI plan generated via {ai_res.provider}:{ai_res.model}.")
                            )
                            if isinstance(proposed, list):
                                return {
                                    "proposed_actions": proposed,
                                    "plan_summary": summary,
                                    "agents_invoked": agents,
                                    "used_llm": True,
                                }
                except Exception as exc:
                    logger.warning("PlannerAgent LLM fallback triggered: %s", exc)

        actions, summary = _deterministic_plan(
            state["command_text"],
            intent,
            state["rooms_snapshot"],
            state["devices_snapshot"],
        )
        return {
            "proposed_actions": actions,
            "plan_summary": summary,
            "agents_invoked": agents,
        }

    async def safety_node(state: MaestroState) -> MaestroState:
        agents = list(state.get("agents_invoked") or [])
        agents.append("SafetyMonitoringAgent")
        report = compute_safety_status(db, user_id)
        valid_ids = {d["id"]: d for d in state["devices_snapshot"]}
        safe_actions: list[dict[str, Any]] = []
        blocked: list[str] = []

        for act in state.get("proposed_actions") or []:
            if not isinstance(act, dict):
                continue
            did = act.get("device_id")
            if did not in valid_ids:
                blocked.append(f"Rejected unknown device_id={did}")
                continue
            dev_info = valid_ids[did]
            # Safety guard: never allow disabling alarm during alert or bypassing confirmation on locks/alarms/cameras
            if dev_info["device_type"] in {"lock", "alarm", "camera"} and not act.get("is_on", True):
                if dev_info["device_type"] == "alarm" and report["overall_status"] == "critical":
                    blocked.append(
                        f"SafetyMonitoringAgent blocked disabling '{dev_info['name']}' during active critical alert."
                    )
                else:
                    blocked.append(
                        f"SafetyMonitoringAgent requires explicit Ziva chat confirmation before unlocking/disabling '{dev_info['name']}'."
                    )
                continue
            safe_actions.append(act)

        return {
            "safety_report": report,
            "proposed_actions": safe_actions,
            "blocked_reasons": blocked,
            "agents_invoked": agents,
        }

    async def energy_node(state: MaestroState) -> MaestroState:
        agents = list(state.get("agents_invoked") or [])
        agents.append("EnergyOptimizationAgent")
        energy = compute_energy_insights(db, user_id)
        return {"energy_report": energy, "agents_invoked": agents}

    async def device_node(state: MaestroState) -> MaestroState:
        agents = list(state.get("agents_invoked") or [])
        agents.append("DeviceAgent")
        executed: list[dict[str, Any]] = []
        dev_lookup = {d.id: d for d in devices}

        for act in state.get("proposed_actions") or []:
            if not isinstance(act, dict) or "device_id" not in act:
                continue
            did = int(act["device_id"])
            dev = dev_lookup.get(did)
            if dev is None or not dev.is_online:
                continue
            updated = await control_device(
                db,
                dev,
                is_on=bool(act.get("is_on", True)),
                state_payload=dict(act.get("state_payload") or {}),
                source="ai_agent",
                manual_override_minutes=0,
                mqtt_publisher=mqtt_publisher,
            )
            executed.append(
                {
                    "device_id": updated.id,
                    "device_name": updated.name,
                    "is_on": updated.is_on,
                    "state_payload": updated.state_payload,
                }
            )
        return {"actions_executed": executed, "agents_invoked": agents}

    async def notification_node(state: MaestroState) -> MaestroState:
        agents = list(state.get("agents_invoked") or [])
        agents.append("NotificationAgent")

        intent = state.get("intent", "general")
        weather = state.get("weather_context", {})
        safety = state.get("safety_report", {})
        energy = state.get("energy_report", {})
        executed = state.get("actions_executed") or []
        blocked = state.get("blocked_reasons") or []

        parts: list[str] = []
        if executed:
            summary_items = ", ".join(
                f"{e['device_name']} → {'ON' if e['is_on'] else 'OFF'}" for e in executed
            )
            parts.append(f"Executed: {summary_items}.")
            await create_notification(
                db,
                user_id=user_id,
                title="Maestro AI Executed Actions",
                message=summary_items,
                category="automation",
                severity="low",
                source_agent="NotificationAgent",
            )
        elif intent == "weather_query":
            parts.append(
                f"Outdoor weather ({weather.get('provider')}): {weather.get('temperature_c')}°C, "
                f"{weather.get('humidity_pct')}% humidity, {weather.get('condition')}."
            )
        elif intent == "energy_audit":
            recs = energy.get("recommendations", [])
            parts.append(
                f"Current home draw: {energy.get('total_power_watts')} W (~{energy.get('estimated_daily_kwh')} kWh/day). "
                f"Potential savings: {energy.get('potential_savings_watts')} W across {len(recs)} recommendation(s)."
            )
        elif intent == "safety_check":
            parts.append(
                f"Safety posture: {safety.get('overall_status', 'nominal').upper()} "
                f"({safety.get('alert_count', 0)} active alert(s))."
            )
        else:
            online_cnt = sum(1 for d in state["devices_snapshot"] if d["is_online"])
            on_cnt = sum(1 for d in state["devices_snapshot"] if d["is_on"])
            parts.append(
                f"Home status: {len(state['rooms_snapshot'])} rooms, {on_cnt}/{online_cnt} online devices active, "
                f"total power {energy.get('total_power_watts', 0)} W, safety {safety.get('overall_status', 'nominal')}, "
                f"outdoor {weather.get('temperature_c')}°C ({weather.get('condition')})."
            )

        if blocked:
            parts.append("Safety Guard: " + " ".join(blocked))
            await create_notification(
                db,
                user_id=user_id,
                title="Maestro Safety Guard",
                message=" ".join(blocked),
                category="safety",
                severity="high",
                source_agent="SafetyMonitoringAgent",
            )

        return {"response_text": " ".join(parts), "agents_invoked": agents}

    graph = StateGraph(MaestroState)
    graph.add_node("supervisor", supervisor_node)
    graph.add_node("memory", memory_node)
    graph.add_node("weather", weather_node)
    graph.add_node("planner", planner_node)
    graph.add_node("safety", safety_node)
    graph.add_node("energy", energy_node)
    graph.add_node("device", device_node)
    graph.add_node("notification", notification_node)

    graph.add_edge(START, "supervisor")
    graph.add_edge("supervisor", "memory")
    graph.add_edge("memory", "weather")
    graph.add_edge("weather", "planner")
    graph.add_edge("planner", "safety")
    graph.add_edge("safety", "energy")
    graph.add_edge("energy", "device")
    graph.add_edge("device", "notification")
    graph.add_edge("notification", END)

    compiled = graph.compile()
    result = await compiled.ainvoke(
        {
            "user_id": user_id,
            "command_text": command_text,
            "input_mode": input_mode,
            "rooms_snapshot": rooms_snapshot,
            "devices_snapshot": devices_snapshot,
            "sensors_snapshot": sensors_snapshot,
            "agents_invoked": [],
        }
    )

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    interaction = AgentInteraction(
        user_id=user_id,
        command_text=command_text,
        input_mode=input_mode,
        intent=result.get("intent", "general"),
        agents_invoked=result.get("agents_invoked", []),
        plan_summary=result.get("plan_summary", ""),
        response_text=result.get("response_text", "Command processed."),
        actions_executed=result.get("actions_executed", []),
        used_llm=bool(result.get("used_llm", False)),
        latency_ms=elapsed_ms,
    )
    db.add(interaction)
    db.commit()
    db.refresh(interaction)
    return interaction
