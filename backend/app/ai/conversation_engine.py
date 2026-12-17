"""Stage 5 Ziva Conversational AI Engine with multi-turn memory, tool loop & safe failover."""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.agents.weather_tool import fetch_outdoor_weather
from app.ai.context_manager import (
    build_session_memory_bundle,
    detect_explicit_language_request,
    load_owned_session,
    load_privacy_safe_home_snapshot,
    redact_sensitive_text,
)
from app.ai.provider_factory import ProviderManager
from app.ai.providers.deterministic import DeterministicProvider
from app.ai.schemas import LLMMessage, ToolExecutionResult
from app.ai.tool_executor import execute_tool_call
from app.ai.tool_registry import get_openai_tool_schemas, select_tools_for_turn
from app.ai.usage_tracker import usage_tracker
from app.core.config import get_settings
from app.iot.mqtt_bridge import mqtt_bridge
from app.models import Device, VoiceTurn
from app.services.device_service import control_device
from app.voice.language_detection.detector import analyze_and_normalize_text
from app.voice.text_to_speech.tts_adapter import get_tts_adapter
from app.voice.voice_session import transcribe_speech_pipeline

MAX_TOOL_ROUNDS = 4

CONFIRM_TOKENS = {"yes", "yeah", "yep", "confirm", "ok", "okay", "sure", "haan", "han", "ho", "हाँ", "हां", "जी", "हो"}
CANCEL_TOKENS = {"no", "nope", "cancel", "stop", "abort", "nahi", "na", "nako", "नहीं", "नाही", "नको"}


def _infer_intent_from_tools(
    tool_calls: list[dict[str, Any]],
    *,
    clarification_required: bool,
    confirmation_required: bool,
    actions_executed: list[dict[str, Any]],
) -> str:
    if confirmation_required:
        return "confirmation_required"
    if clarification_required:
        return "clarification_required"
    if actions_executed:
        names = {tc.get("name") for tc in tool_calls}
        if "activate_scene" in names:
            return "scene_plan"
        if len(actions_executed) > 1 or bool(names & {"control_room", "control_device_category"}):
            return "multi_action_control"
        return "device_control"
    if tool_calls:
        first_name = str(tool_calls[0].get("name") or "")
        if "weather" in first_name:
            return "weather_query"
        if "sensor" in first_name:
            return "sensor_query"
        if any(k in first_name for k in ("reminder", "alarm", "timer", "task")):
            return "productivity"
        if "insight" in first_name:
            return "home_insights"
        if any(k in first_name for k in ("device", "room")):
            return "status_query"
        if "language" in first_name:
            return "language_switch"
        return "tool_assisted_query"
    return "conversation"


def _build_system_prompt(
    *,
    response_language: str,
    home_snapshot: dict[str, Any],
    weather: dict[str, Any],
    memory_bundle: dict[str, Any],
    context_ref: str | None = None,
) -> str:
    language_guide = {
        "en-IN": "English (warm, natural Indian smart-home assistant tone)",
        "hi-IN": "Hindi in natural Devanagari script (हिन्दी)",
        "mr-IN": "Marathi in natural Devanagari script (मराठी)",
        "hi-en": "Hinglish (natural conversational Romanized Hindi-English code-switching)",
        "mr-en": "Marathi-English (natural conversational Romanized Marathi-English code-switching)",
    }.get(response_language, response_language)

    context_payload = {
        "target_response_language": response_language,
        "rooms": home_snapshot["rooms"],
        "devices": home_snapshot["devices"],
        "sensors": home_snapshot["sensors"],
        "weather": weather,
        "resolved_context": memory_bundle["resolved_context"],
        "durable_memories": memory_bundle.get("durable_memories", []),
        "upcoming_events": memory_bundle.get("upcoming_events", []),
        "conversation_summary": memory_bundle["conversation_summary"],
        "last_target": {
            "device_id": memory_bundle["last_device_id"],
            "device_name": memory_bundle["last_device_name"],
            "room_id": memory_bundle["last_room_id"],
            "room_name": memory_bundle["last_room_name"],
            "last_action": memory_bundle["last_action"],
        },
        "context_ref": context_ref,
    }

    return (
        "You are Ziva, an intelligent, natural, Alexa-like multilingual smart-home voice and chat assistant "
        "for Ambient Home Automation Maestro.\n"
        f"LANGUAGE POLICY: Respond naturally in {language_guide}. Switch or stay in the user's requested language cleanly.\n"
        "CONVERSATIONAL INTELLIGENCE RULES:\n"
        "1. Distinguish casual conversation/questions (e.g., greetings, 'Aaj bahut garmi hai', 'Tell me a fun fact') from "
        "actual device control commands. For comfort statements like 'Aaj bahut garmi hai', check relevant devices/sensors "
        "and warmly ask if they want the fan or AC turned on.\n"
        "2. Resolve multi-turn references ('it', 'that one', 'there', 'same room', 'previous one', 'actually bedroom ka kar do', "
        "'उसे', 'तिथे') using `recent_turns`, `conversation_summary`, and `last_target`.\n"
        "3. For ambiguous single-device commands across multiple rooms (e.g. 'turn on the light' when multiple rooms have lights "
        "and no room context is bound), call `request_clarification` or ask which room/device before mutating.\n"
        "4. For multi-intent requests (e.g. 'turn off living room lights, set bedroom fan to 2, and check temperature'), "
        "issue multiple appropriate tool calls so all valid requests are executed and summarized accurately.\n"
        "5. HONESTY & TOOL EXECUTION: For device MUTATION commands, device IDs are already in `LIVE AUTHENTICATED HOME CONTEXT` — "
        "issue the mutating tool directly (`control_device`, `set_brightness`, `set_temperature`, `set_fan_speed`, "
        "`control_room`, `control_device_category`, `activate_scene`, or `schedule_device_action`) without calling `get_devices` first. "
        "Use `control_device(device_id=..., is_on=...)` for simple ON/OFF power commands (including fans); use `set_fan_speed` ONLY when a specific speed level (1-3) is requested. "
        "For explicit READ/QUERY requests (listing rooms/devices, checking how many/which devices are on, reading indoor temperature/humidity/sensors, or recalling saved preferences/memories), "
        "ALWAYS call the corresponding read tool (`get_rooms`, `get_devices`, `get_sensor_readings`, `get_memories`) to verify live state. "
        "When the user explicitly asks to switch or speak in a specific language (e.g., Marathi, Hindi, English), call `set_response_language(language_code=...)` and reply in that language. "
        "When the user asks you to remember a new fact/preference, call `save_memory`; when updating an existing preference/memory, call `update_memory`; when forgetting one, call `delete_memory`. "
        "When the user asks about or creates schedule events, invoke `list_calendar_events` or `create_calendar_event`. "
        "NEVER claim an action or schedule succeeded unless its tool actually executed and returned `status='ok'` in this turn.\n"
        "6. SAFETY CONFIRMATION GATE: For `lock` devices (`device_type='lock'`), `is_on=true` (`locked=true`) means LOCKED "
        "and `is_on=false` (`locked=false`) means UNLOCKED. Whenever the user asks to unlock a lock or disarm an alarm/camera "
        "(e.g., 'Unlock my front door'), you MUST IMMEDIATELY invoke `control_device(device_id=..., is_on=false)`. "
        "Calling `control_device` on a lock/alarm NEVER unlocks it directly—the backend safety gate intercepts it, keeps the lock unchanged, "
        "and returns `status='confirmation_required'` so Ziva displays Confirm/Cancel buttons. Do NOT ask yes/no in text without calling `control_device`.\n"
        f"\nLIVE AUTHENTICATED HOME CONTEXT:\n{json.dumps(context_payload, ensure_ascii=False, separators=(',', ':'))}"
    )


def _enforce_execution_grounding(reply_text: str, results: list[ToolExecutionResult]) -> str:
    """Guarantee that failed/unverified/confirmation-gated tool executions are never reported as completed."""
    if not results:
        return reply_text
    mutating = {"control_device", "set_brightness", "set_temperature", "set_fan_speed", "control_room", "control_device_category", "schedule_device_action"}
    failed = [r for r in results if r.name in mutating and r.status in {"error", "blocked", "timeout"}]
    if failed:
        details = "; ".join(f"{r.name}: {r.error or r.status}" for r in failed)
        return (
            f"Execution could not be verified ({details}). "
            "No unverified device state change was confirmed."
        )
    conf_gated = [r for r in results if r.status == "confirmation_required"]
    if conf_gated and any(w in reply_text.lower() for w in ("unlocked", "disarmed", "opened the garage")):
        return "Explicit confirmation is required before executing this safety-critical action. Reply 'yes' to confirm."
    return reply_text


def _summarize_tool_results_fallback(results: list[ToolExecutionResult]) -> str:
    if not results:
        return "I have processed your request."
    parts: list[str] = []
    for res in results:
        if res.status == "confirmation_required":
            parts.append("Confirmation required before executing this sensitive action. Reply 'yes' to confirm.")
        elif res.status == "clarification_required":
            parts.append(str(res.data.get("question") or "Could you clarify which room or device you meant?"))
        elif res.status in {"error", "blocked"}:
            parts.append(f"{res.name}: {res.error or 'blocked'}")
        elif res.actions_executed:
            names = ", ".join(
                f"{a['device_name']} -> {'ON' if a['is_on'] else 'OFF'}" for a in res.actions_executed
            )
            parts.append(f"Updated {names}.")
        else:
            parts.append(f"{res.name} completed.")
    return " ".join(parts)


async def _handle_pending_confirmation(
    db: Session,
    *,
    user_id: int,
    session_uuid: str,
    raw_utterance: str,
    tokens: set[str],
    context_state: dict[str, Any],
    dev_lookup: dict[int, Device],
    response_language: str,
) -> dict[str, Any] | None:
    pending_conf = context_state.get("pending_confirmation")
    if not isinstance(pending_conf, dict) or not pending_conf.get("actions"):
        return None

    # Enforce strict user + session binding
    bound_uid = pending_conf.get("user_id")
    bound_sid = pending_conf.get("session_uuid")
    if (bound_uid is not None and int(bound_uid) != user_id) or (
        bound_sid is not None and str(bound_sid) != session_uuid
    ):
        return {
            "intent": "confirmation_unauthorized",
            "actions_executed": [],
            "reply_text": "Pending confirmation does not match your active session and was rejected for safety.",
            "clear_pending_confirmation": True,
        }

    # Enforce expiration TTL
    expires_raw = pending_conf.get("expires_at")
    if expires_raw:
        try:
            expires_dt = datetime.fromisoformat(str(expires_raw))
            if expires_dt.tzinfo is None:
                expires_dt = expires_dt.replace(tzinfo=UTC)
            if datetime.now(UTC) > expires_dt:
                return {
                    "intent": "confirmation_expired",
                    "actions_executed": [],
                    "reply_text": "That confirmation request expired for your safety. Please issue your command again.",
                    "clear_pending_confirmation": True,
                }
        except ValueError:
            return {
                "intent": "confirmation_expired",
                "actions_executed": [],
                "reply_text": "Invalid confirmation timestamp. Please issue your command again.",
                "clear_pending_confirmation": True,
            }

    if tokens & CANCEL_TOKENS:
        reply = (
            "ठीक है, वह कार्रवाई रद्द कर दी गई है।"
            if response_language in {"hi-IN", "hi-en"}
            else "ठीक आहे, ती कृती रद्द केली आहे."
            if response_language in {"mr-IN", "mr-en"}
            else "Okay, cancelled that action."
        )
        return {
            "intent": "batch_control_cancelled",
            "actions_executed": [],
            "reply_text": reply,
            "clear_pending_confirmation": True,
        }

    if tokens & CONFIRM_TOKENS:
        pending_ids: set[int] = set()
        for act in pending_conf["actions"]:
            try:
                did = int(act["device_id"])
            except (KeyError, TypeError, ValueError):
                return {
                    "intent": "confirmation_unauthorized",
                    "actions_executed": [],
                    "reply_text": "Invalid pending confirmation payload; nothing was executed.",
                    "clear_pending_confirmation": True,
                }
            if did not in dev_lookup:
                return {
                    "intent": "confirmation_unauthorized",
                    "actions_executed": [],
                    "reply_text": "Pending device is not owned by the authenticated user; confirmation rejected.",
                    "clear_pending_confirmation": True,
                }
            pending_ids.add(did)

        # Reject confirmation if user explicitly named a DIFFERENT owned device in the confirmation message
        lower_text = raw_utterance.lower()
        for other_id, other_dev in dev_lookup.items():
            if other_id in pending_ids:
                continue
            other_name_low = other_dev.name.lower()
            if other_name_low in lower_text:
                return {
                    "intent": "confirmation_mismatch",
                    "actions_executed": [],
                    "reply_text": (
                        f"You referenced '{other_dev.name}', which does not match the pending confirmation. "
                        "Cancelled for safety."
                    ),
                    "clear_pending_confirmation": True,
                }

        executed: list[dict[str, Any]] = []
        for act in pending_conf["actions"]:
            did = int(act["device_id"])
            dev = dev_lookup.get(did)
            if dev is None or not dev.is_online:
                continue
            updated = await control_device(
                db,
                dev,
                is_on=bool(act.get("is_on", True)),
                state_payload=dict(act.get("state_payload") or {}),
                source="voice_assistant",
                manual_override_minutes=15,
                mqtt_publisher=mqtt_bridge,
            )
            executed.append(
                {
                    "device_id": updated.id,
                    "device_name": updated.name,
                    "room_id": updated.room_id,
                    "device_type": updated.device_type,
                    "is_on": updated.is_on,
                    "state_payload": dict(updated.state_payload or {}),
                }
            )
        names = ", ".join(f"{a['device_name']} -> {'ON' if a['is_on'] else 'OFF'}" for a in executed)
        if not executed:
            reply = (
                "कोई भी लक्षित डिवाइस ऑनलाइन नहीं मिला, इसलिए कार्रवाई नहीं की गई।"
                if response_language in {"hi-IN", "hi-en"}
                else "लक्ष्य उपकरण ऑफलाइन असल्यामुळे कृती पूर्ण झाली नाही."
                if response_language in {"mr-IN", "mr-en"}
                else "Confirmed, but target device is offline or unavailable, so no action was executed."
            )
            return {
                "intent": "device_offline",
                "actions_executed": [],
                "reply_text": reply,
                "clear_pending_confirmation": True,
            }
        reply = (
            f"ठीक है, {names} पूरा कर दिया है।"
            if response_language in {"hi-IN", "hi-en"}
            else f"हो, {names} पूर्ण केली आहे."
            if response_language in {"mr-IN", "mr-en"}
            else f"Confirmed and executed: {names}."
        )
        return {
            "intent": "batch_control_confirmed",
            "actions_executed": executed,
            "reply_text": reply,
            "clear_pending_confirmation": True,
        }

    return None


class ConversationEngine:
    """Unified Stage 5 conversational engine backing `/api/v1/ai/chat`, `/api/v1/voice/chat`, and `/ws/voice`."""

    async def process_turn(
        self,
        db: Session,
        *,
        user_id: int,
        session_uuid: str | None = None,
        text: str | None = None,
        audio_base64: str | None = None,
        raw_bytes: bytes | None = None,
        audio_format: str = "wav",
        sample_rate: int = 16000,
        channels: int = 1,
        language_hint: str | None = None,
        include_tts: bool = True,
        context_ref: str | None = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        session, pref = load_owned_session(
            db,
            user_id=user_id,
            session_uuid=session_uuid,
            language_hint=language_hint,
        )

        # 1. Input ingestion (audio or text)
        asr_status = "ok"
        if raw_bytes is not None or audio_base64:
            speech = await transcribe_speech_pipeline(
                db,
                user_id=user_id,
                session_uuid=session.session_uuid,
                raw_bytes=raw_bytes,
                audio_base64=audio_base64,
                audio_format=audio_format,
                sample_rate=sample_rate,
                channels=channels,
                text_hint=text,
                language_hint=language_hint,
            )
            asr_status = str(speech.get("asr_status") or "ok")
            raw_utterance = speech["raw_transcript"] or (text or "").strip()
            normalized_utterance = speech["normalized_transcript"]
            detected_language = speech["detected_language"]
            code_switched = speech["code_switched"]
            wake_word_detected = speech["wake_word_detected"]
        else:
            if not text or not text.strip():
                raise ValueError("Either text or audio payload must be provided.")
            raw_utterance = text.strip()
            analysis = analyze_and_normalize_text(
                raw_utterance,
                preferred_language=language_hint or session.preferred_language,
            )
            normalized_utterance = analysis.normalized_transcript
            detected_language = analysis.detected_language
            code_switched = analysis.code_switched
            wake_word_detected = analysis.wake_word_detected
            session.turn_count += 1
            session.last_detected_language = detected_language
            session.last_activity_at = datetime.now(UTC)
            db.commit()

        # Check explicit conversational language preference override ("Marathi madhe bol na")
        requested_lang = detect_explicit_language_request(raw_utterance)
        if requested_lang:
            session.preferred_language = requested_lang
            db.commit()

        if language_hint and language_hint != "auto":
            response_language = language_hint
        elif session.preferred_language and session.preferred_language != "auto":
            response_language = session.preferred_language
        elif pref.preferred_language and pref.preferred_language != "auto":
            response_language = pref.preferred_language
        else:
            response_language = detected_language

        # Empty-transcript guard (identical safe response without mutating smart-home state)
        if not raw_utterance.strip():
            empty_prompt = self._empty_transcript_prompt(asr_status, response_language)
            return {
                "session_uuid": session.session_uuid,
                "turn_id": 0,
                "user_utterance": "",
                "normalized_utterance": "",
                "detected_language": detected_language,
                "response_language": response_language,
                "code_switched": False,
                "wake_word_detected": False,
                "intent": "empty_transcript",
                "resolved_context": {"asr_status": asr_status},
                "actions_executed": [],
                "tool_calls": [],
                "tool_execution_results": [],
                "assistant_reply": empty_prompt,
                "llm_provider": "ziva_asr_guard",
                "model_used": "ziva_asr_guard",
                "used_remote_llm": False,
                "clarification_required": False,
                "confirmation_required": False,
                "tts_provider": "none",
                "tts_audio_base64": None,
                "tts_mime_type": None,
                "audio_retained": False,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "created_at": datetime.now(UTC),
            }

        # 2. Load privacy-safe user-owned state & multi-turn memory
        rooms, devices, _sensors, home_snapshot = load_privacy_safe_home_snapshot(db, user_id=user_id)
        room_map = {r.id: r for r in rooms}
        dev_lookup = {d.id: d for d in devices}
        memory_bundle = build_session_memory_bundle(
            db,
            user_id=user_id,
            session=session,
            normalized_utterance=normalized_utterance,
            rooms_snap=home_snapshot["rooms"],
        )
        weather = await fetch_outdoor_weather()

        context_state = dict(memory_bundle["context_state"])
        resolved_context = dict(memory_bundle["resolved_context"])
        lower = normalized_utterance.lower()
        tokens = set(re.findall(r"[\w\u0900-\u097F]+", lower)) | set(
            re.findall(r"[\w\u0900-\u097F]+", raw_utterance.lower())
        )

        all_tool_calls: list[dict[str, Any]] = []
        all_tool_results: list[dict[str, Any]] = []
        actions_executed: list[dict[str, Any]] = []
        pending_confirmation: dict[str, Any] | None = None
        clear_pending_confirmation = False
        pending_clarification: dict[str, Any] | None = None
        clear_pending_clarification = False
        clarification_required = False
        confirmation_required = False

        # 3. Check pending sensitive confirmation follow-up first
        conf_outcome = await _handle_pending_confirmation(
            db,
            user_id=user_id,
            session_uuid=session.session_uuid,
            raw_utterance=raw_utterance,
            tokens=tokens,
            context_state=context_state,
            dev_lookup=dev_lookup,
            response_language=response_language,
        )
        if conf_outcome is not None:
            final_intent = conf_outcome["intent"]
            actions_executed = conf_outcome["actions_executed"]
            reply_text = conf_outcome["reply_text"]
            clear_pending_confirmation = bool(conf_outcome["clear_pending_confirmation"])
            llm_provider = "ziva_safety_guard"
            model_used = "confirmation_guard"
            used_remote_llm = False
        else:
            # 4. Run active Stage 5 LLM provider chain or clean deterministic fallback
            provider_mgr = ProviderManager(get_settings())
            llm_candidates = provider_mgr.get_llm_candidates(operating_mode=session.operating_mode)
            used_llm_pipeline = False
            reply_text = ""
            final_intent = "conversation"
            llm_provider = "deterministic"
            model_used = "deterministic_multilingual"
            used_remote_llm = False

            if llm_candidates:
                system_prompt = _build_system_prompt(
                    response_language=response_language,
                    home_snapshot=home_snapshot,
                    weather=weather,
                    memory_bundle=memory_bundle,
                    context_ref=context_ref,
                )
                llm_messages: list[LLMMessage] = [LLMMessage(role="system", content=system_prompt)]
                for rt in memory_bundle["recent_turns"]:
                    llm_messages.append(LLMMessage(role="user", content=rt["user"]))
                    llm_messages.append(LLMMessage(role="assistant", content=rt["assistant"]))
                llm_messages.append(LLMMessage(role="user", content=redact_sensitive_text(raw_utterance)))

                s_cfg = get_settings()
                use_compact = (
                    session.operating_mode == "local"
                    or (s_cfg.AI_PRIMARY_PROVIDER == "ollama" and s_cfg.OLLAMA_ENABLED)
                )
                tool_schemas = (
                    select_tools_for_turn(raw_utterance, compact=True)
                    if use_compact
                    else get_openai_tool_schemas()
                )
                parsed_results: list[ToolExecutionResult] = []
                skipped_reasons: list[dict[str, str]] = []

                for _round in range(MAX_TOOL_ROUNDS):
                    llm_res, round_errors = await provider_mgr.call_first_available_llm(
                        user_id=user_id,
                        messages=llm_messages,
                        tools=tool_schemas,
                        operating_mode=session.operating_mode,
                    )
                    skipped_reasons.extend(round_errors)
                    if llm_res is None:
                        break

                    used_llm_pipeline = True
                    llm_provider = f"{llm_res.provider}:{llm_res.model}"
                    model_used = llm_res.model
                    used_remote_llm = llm_res.used_remote_llm

                    if not llm_res.tool_calls:
                        reply_text = llm_res.reply_text.strip()
                        break

                    llm_messages.append(
                        LLMMessage(
                            role="assistant",
                            content=llm_res.reply_text,
                            tool_calls=llm_res.tool_calls,
                        )
                    )

                    for tc in llm_res.tool_calls:
                        all_tool_calls.append({"id": tc.id, "name": tc.name, "arguments": tc.arguments})
                        exec_res = await execute_tool_call(
                            db,
                            user_id=user_id,
                            session=session,
                            tool_call=tc,
                            context_summary_snapshot={
                                "conversation_summary": memory_bundle["conversation_summary"],
                                "recent_turns": memory_bundle["recent_turns"],
                                "last_device_id": memory_bundle["last_device_id"],
                                "last_device_name": memory_bundle["last_device_name"],
                                "last_room_id": memory_bundle["last_room_id"],
                                "last_room_name": memory_bundle["last_room_name"],
                            },
                        )
                        parsed_results.append(exec_res)
                        all_tool_results.append(exec_res.model_dump())
                        if exec_res.actions_executed:
                            actions_executed.extend(exec_res.actions_executed)
                        if exec_res.status == "confirmation_required":
                            confirmation_required = True
                            pending_confirmation = exec_res.data.get("pending_confirmation")
                        elif exec_res.status == "clarification_required":
                            clarification_required = True
                            pending_clarification = {
                                "candidate_ids": exec_res.data.get("candidate_ids", []),
                                "action_template": exec_res.data.get("action_template", {}),
                            }
                        elif exec_res.name == "set_response_language" and exec_res.status == "ok":
                            response_language = str(exec_res.data.get("preferred_language") or response_language)

                        llm_messages.append(
                            LLMMessage(
                                role="tool",
                                tool_call_id=tc.id,
                                tool_name=tc.name,
                                content=json.dumps(
                                    {
                                        "status": exec_res.status,
                                        "data": exec_res.data,
                                        "error": exec_res.error,
                                    },
                                    ensure_ascii=False,
                                ),
                            )
                        )

                if used_llm_pipeline:
                    if not reply_text:
                        reply_text = _summarize_tool_results_fallback(parsed_results)
                    reply_text = _enforce_execution_grounding(reply_text, parsed_results)
                    final_intent = _infer_intent_from_tools(
                        all_tool_calls,
                        clarification_required=clarification_required,
                        confirmation_required=confirmation_required,
                        actions_executed=actions_executed,
                    )
                    if actions_executed:
                        clear_pending_clarification = True
                if skipped_reasons:
                    resolved_context["provider_fallback_notes"] = skipped_reasons

            if not used_llm_pipeline:
                # Deterministic fallback (either configured mode or automatic resilience failover)
                det = await DeterministicProvider().execute_deterministic_turn(
                    db,
                    user_id=user_id,
                    raw_utterance=raw_utterance,
                    normalized_utterance=normalized_utterance,
                    response_language=response_language,
                    code_switched=code_switched,
                    rooms=rooms,
                    devices=devices,
                    context_state=context_state,
                    resolved_context=resolved_context,
                    recent_turns=memory_bundle["recent_turns"],
                    weather=weather,
                )
                reply_text = det["reply_text"]
                final_intent = det["intent"]
                resolved_context = det["resolved_context"]
                llm_provider = det["provider_label"]
                model_used = det["model_label"]
                used_remote_llm = False
                pending_confirmation = det["pending_confirmation"]
                clear_pending_confirmation = det["clear_pending_confirmation"]
                pending_clarification = det["pending_clarification"]
                clear_pending_clarification = det["clear_pending_clarification"]
                clarification_required = final_intent == "clarification_required"
                confirmation_required = final_intent == "confirmation_required"

                for act in det["proposed_actions"]:
                    try:
                        did = int(act["device_id"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    dev = dev_lookup.get(did)
                    if dev is None or not dev.is_online:
                        continue
                    updated = await control_device(
                        db,
                        dev,
                        is_on=bool(act.get("is_on", True)),
                        state_payload=dict(act.get("state_payload") or {}),
                        source="voice_assistant",
                        manual_override_minutes=15,
                        mqtt_publisher=mqtt_bridge,
                    )
                    actions_executed.append(
                        {
                            "device_id": updated.id,
                            "device_name": updated.name,
                            "room_id": updated.room_id,
                            "device_type": updated.device_type,
                            "is_on": updated.is_on,
                            "state_payload": dict(updated.state_payload or {}),
                        }
                    )

                usage_tracker.mark_success(
                    provider="deterministic",
                    model=model_used,
                    user_id=user_id,
                    latency_ms=int((time.perf_counter() - t0) * 1000),
                )
                if (
                    resolved_context.get("provider_fallback_notes")
                    and not actions_executed
                    and not confirmation_required
                    and not clarification_required
                ):
                    down_names = ", ".join(
                        str(item.get("provider", "ai")) for item in resolved_context["provider_fallback_notes"]
                    )
                    reply_text = (
                        f"[Provider unavailable ({down_names}); running offline deterministic fallback — "
                        f"no unverified AI action was executed.] {reply_text}"
                    )

        # 5. Persist updated session context cleanly
        next_context = dict(context_state)
        next_context["last_language"] = response_language
        next_context["last_intent"] = final_intent
        next_context["conversation_summary"] = memory_bundle["conversation_summary"]

        if clear_pending_confirmation:
            next_context.pop("pending_confirmation", None)
        if pending_confirmation is not None:
            now_conf = datetime.now(UTC)
            stamped = dict(pending_confirmation)
            stamped.setdefault("confirmation_id", uuid.uuid4().hex)
            stamped["user_id"] = user_id
            stamped["session_uuid"] = session.session_uuid
            stamped.setdefault("created_at", now_conf.isoformat())
            stamped.setdefault("expires_at", (now_conf + timedelta(seconds=180)).isoformat())
            next_context["pending_confirmation"] = stamped
            resolved_context["requires_confirmation"] = True
            resolved_context["pending_confirmation_preview"] = {
                "confirmation_id": stamped["confirmation_id"],
                "reason": stamped.get("reason", "Sensitive device action"),
                "devices": [
                    dev_lookup[int(a["device_id"])].name
                    for a in stamped.get("actions", [])
                    if isinstance(a, dict) and str(a.get("device_id", "")).isdigit() and int(a["device_id"]) in dev_lookup
                ],
                "expires_at": stamped["expires_at"],
            }

        if clear_pending_clarification:
            next_context.pop("pending_clarification", None)
        if pending_clarification is not None:
            next_context["pending_clarification"] = pending_clarification

        if actions_executed:
            last_act = actions_executed[-1]
            r_obj = room_map.get(int(last_act["room_id"]))
            next_context["last_device_id"] = last_act["device_id"]
            next_context["last_device_name"] = last_act["device_name"]
            next_context["last_device_type"] = last_act["device_type"]
            next_context["last_action"] = {
                "is_on": last_act["is_on"],
                "state_payload": last_act.get("state_payload", {}),
            }
            if r_obj is not None:
                next_context["last_room_id"] = r_obj.id
                next_context["last_room_name"] = r_obj.name
        elif "explicit_room_id" in resolved_context:
            next_context["last_room_id"] = resolved_context["explicit_room_id"]
            next_context["last_room_name"] = resolved_context["explicit_room_name"]

        session.context_state = next_context
        session.last_activity_at = datetime.now(UTC)

        # 6. Optional TTS synthesis
        tts_provider = "none"
        tts_audio_b64: str | None = None
        tts_mime: str | None = None
        if include_tts and reply_text:
            tts_res = await get_tts_adapter().synthesize(reply_text, language=response_language)
            tts_provider = tts_res.provider
            tts_audio_b64 = tts_res.audio_base64
            tts_mime = tts_res.mime_type if tts_audio_b64 else None

        if all_tool_calls:
            resolved_context["tool_calls"] = all_tool_calls
        if all_tool_results:
            resolved_context["tool_execution_results"] = all_tool_results

        latency_ms = int((time.perf_counter() - t0) * 1000)
        turn = VoiceTurn(
            session_id=session.id,
            user_id=user_id,
            user_utterance=raw_utterance,
            normalized_utterance=normalized_utterance,
            detected_language=detected_language,
            code_switched=code_switched,
            assistant_reply=reply_text,
            intent=final_intent,
            resolved_context=resolved_context,
            actions_executed=actions_executed,
            llm_provider=llm_provider,
            tts_provider=tts_provider,
            latency_ms=latency_ms,
        )
        db.add(turn)
        db.commit()
        db.refresh(turn)

        return {
            "session_uuid": session.session_uuid,
            "turn_id": turn.id,
            "user_utterance": raw_utterance,
            "normalized_utterance": normalized_utterance,
            "detected_language": detected_language,
            "response_language": response_language,
            "code_switched": code_switched,
            "wake_word_detected": wake_word_detected,
            "intent": final_intent,
            "resolved_context": resolved_context,
            "actions_executed": actions_executed,
            "tool_calls": all_tool_calls,
            "tool_execution_results": all_tool_results,
            "assistant_reply": reply_text,
            "llm_provider": llm_provider,
            "model_used": model_used,
            "used_remote_llm": used_remote_llm,
            "clarification_required": clarification_required,
            "confirmation_required": confirmation_required,
            "tts_provider": tts_provider,
            "tts_audio_base64": tts_audio_b64,
            "tts_mime_type": tts_mime,
            "audio_retained": False,
            "latency_ms": latency_ms,
            "created_at": turn.created_at,
        }

    @staticmethod
    def _empty_transcript_prompt(asr_status: str, response_language: str) -> str:
        if asr_status == "asr_model_unconfigured":
            return (
                "No server ASR model is active on this host — configure Gemini or Faster-Whisper ASR, "
                "use Chrome/Edge Web Speech, or type your command below."
            )
        if asr_status.startswith("remote_error_"):
            code = asr_status.replace("remote_error_", "")
            return (
                f"Server audio transcription returned HTTP {code} — please retry or type your command below."
            )
        if asr_status in {"asr_request_failed", "audio_decode_error"}:
            return (
                f"Server audio transcription failed ({asr_status}) — please retry or type your command below."
            )
        if response_language in {"mr-IN", "mr-en"}:
            return "मला स्पष्ट ऐकू आले नाही — कृपया तुमची आज्ञा पुन्हा सांगा किंवा खाली टाइप करा."
        if response_language in {"hi-IN", "hi-en"}:
            return "मुझे स्पष्ट सुनाई नहीं दिया — कृपया दोबारा बोलें या नीचे टाइप करें।"
        return "I didn't catch any speech — please repeat your command or type it below."


conversation_engine = ConversationEngine()


async def run_ai_conversation_turn(
    db: Session,
    *,
    user_id: int,
    session_uuid: str | None = None,
    text: str | None = None,
    audio_base64: str | None = None,
    raw_bytes: bytes | None = None,
    audio_format: str = "wav",
    sample_rate: int = 16000,
    channels: int = 1,
    language_hint: str | None = None,
    include_tts: bool = True,
    context_ref: str | None = None,
) -> dict[str, Any]:
    return await conversation_engine.process_turn(
        db,
        user_id=user_id,
        session_uuid=session_uuid,
        text=text,
        audio_base64=audio_base64,
        raw_bytes=raw_bytes,
        audio_format=audio_format,
        sample_rate=sample_rate,
        channels=channels,
        language_hint=language_hint,
        include_tts=include_tts,
        context_ref=context_ref,
    )
