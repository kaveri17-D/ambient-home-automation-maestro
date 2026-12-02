"""Multi-turn multilingual conversation memory and coreference resolution for Ziva."""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.agents.weather_tool import fetch_outdoor_weather
from app.iot.mqtt_bridge import mqtt_bridge
from app.models import Device, Room, VoiceSession, VoiceTurn
from app.services.device_service import control_device
from app.voice.language_detection.detector import analyze_and_normalize_text
from app.voice.llm.llm_adapter import _localize_reply, get_voice_llm_adapter
from app.voice.text_to_speech.tts_adapter import get_tts_adapter
from app.voice.tool_router.router import route_smart_home_tools
from app.voice.voice_session import (
    create_or_resume_session,
    get_or_create_preferences,
    transcribe_speech_pipeline,
)

DEVICE_PRONOUNS = {
    "it",
    "that",
    "this",
    "use",
    "usko",
    "isko",
    "usse",
    "te",
    "tyala",
    "tila",
    "उसे",
    "उसको",
    "इसे",
    "इसको",
    "वो",
    "त्याला",
    "तीला",
    "ते",
    "ती",
}

EXPLICIT_DEVICE_KEYWORDS = {
    "light",
    "lights",
    "lamp",
    "bulb",
    "fan",
    "fans",
    "ac",
    "aircon",
    "plug",
    "socket",
    "curtain",
    "curtains",
    "lock",
    "door",
    "camera",
    "thermostat",
}

ROOM_CARRYOVER_HINTS = {
    "wahan",
    "vahan",
    "there",
    "tithe",
    "तिथे",
    "वहाँ",
    "वहां",
    "bhi",
    "also",
    "too",
    "भी",
    "सुद्धा",
    "पण",
    "ab",
    "abhi",
    "now",
    "आता",
    "अभी",
}


def resolve_conversational_context(
    normalized_utterance: str,
    context_state: dict[str, Any],
    rooms: list[dict[str, Any]],
) -> dict[str, Any]:
    """Resolve pronoun and room carry-over references from previous session turns."""
    lower = normalized_utterance.lower()
    tokens = set(re.findall(r"[\w\u0900-\u097F]+", lower))

    explicit_room = None
    for room in rooms:
        r_name = room["name"].lower()
        short_tokens = [w for w in r_name.split() if len(w) >= 4]
        if r_name in lower or any(st in tokens for st in short_tokens):
            explicit_room = room
            break

    has_explicit_device = bool(tokens & EXPLICIT_DEVICE_KEYWORDS)
    has_device_pronoun = bool(tokens & DEVICE_PRONOUNS)

    resolved: dict[str, Any] = {}
    if explicit_room is not None:
        resolved["explicit_room_id"] = explicit_room["id"]
        resolved["explicit_room_name"] = explicit_room["name"]

    # Case 1: Pronoun reference ("उसे बंद कर दो", "turn it off", "ते बंद कर")
    if has_device_pronoun and not has_explicit_device and context_state.get("last_device_id"):
        resolved["coreference_type"] = "device_pronoun"
        resolved["resolved_device_id"] = context_state["last_device_id"]
        resolved["resolved_device_name"] = context_state.get("last_device_name")
        if context_state.get("last_room_id"):
            resolved["resolved_room_id"] = context_state["last_room_id"]
            resolved["resolved_room_name"] = context_state.get("last_room_name")
        return resolved

    # Case 2: Room carry-over ("Ab fan bhi chalu kar", "lights off too")
    if (
        explicit_room is None
        and has_explicit_device
        and context_state.get("last_room_id")
        and (tokens & ROOM_CARRYOVER_HINTS or True)
    ):
        # Only bind room carry-over if the previous turn had an active room in this session
        resolved["coreference_type"] = "room_carryover"
        resolved["resolved_room_id"] = context_state["last_room_id"]
        resolved["resolved_room_name"] = context_state.get("last_room_name")

    return resolved


async def process_voice_chat_turn(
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
) -> dict[str, Any]:
    """Execute a full Stage 3 multilingual conversation turn with memory & tool validation."""
    t0 = time.perf_counter()
    pref = get_or_create_preferences(db, user_id)

    if session_uuid:
        session = db.scalar(
            select(VoiceSession).where(
                VoiceSession.session_uuid == session_uuid,
                VoiceSession.user_id == user_id,
            )
        )
        if session is None:
            raise PermissionError("Voice session not found for current user.")
    else:
        session = create_or_resume_session(db, user_id=user_id)

    # Step 1: Audio / Text Speech Pipeline (Stage 1)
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

    response_language = (
        pref.preferred_language if pref.preferred_language != "auto" else detected_language
    )

    if not raw_utterance.strip():
        if asr_status == "asr_model_unconfigured":
            empty_prompt = (
                "Server audio transcription requires HF_TOKEN — enable Chrome/Edge Web Speech, "
                "set HF_TOKEN in Vercel, or type your command below."
            )
        elif asr_status.startswith("remote_error_"):
            code = asr_status.replace("remote_error_", "")
            empty_prompt = (
                f"Hugging Face audio transcription returned HTTP {code} — check that your HF_TOKEN "
                "has 'Make calls to Inference Providers' permission enabled, or type your command below."
            )
        else:
            empty_prompt = (
                "मला स्पष्ट ऐकू आले नाही — कृपया तुमची आज्ञा पुन्हा सांगा किंवा खाली टाइप करा."
                if response_language in {"mr-IN", "mr-en"}
                else "मुझे स्पष्ट सुनाई नहीं दिया — कृपया दोबारा बोलें या नीचे टाइप करें।"
                if response_language in {"hi-IN", "hi-en"}
                else "I didn't catch any speech — please repeat your command or type it below."
            )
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
            "assistant_reply": empty_prompt,
            "llm_provider": "ziva_asr_guard",
            "used_remote_llm": False,
            "tts_provider": "none",
            "tts_audio_base64": None,
            "tts_mime_type": None,
            "audio_retained": False,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "created_at": datetime.now(UTC),
        }

    # Step 2: Load strictly user-owned rooms, devices & recent session turns
    rooms = list(db.scalars(select(Room).where(Room.user_id == user_id)))
    room_map = {r.id: r for r in rooms}
    room_ids = list(room_map.keys())
    devices = list(db.scalars(select(Device).where(Device.room_id.in_(room_ids)))) if room_ids else []
    dev_lookup = {d.id: d for d in devices}

    rooms_snap = [
        {"id": r.id, "name": r.name, "is_occupied": r.is_occupied, "target_temp": r.target_temperature}
        for r in rooms
    ]
    devices_snap = [
        {
            "id": d.id,
            "room_id": d.room_id,
            "name": d.name,
            "device_type": d.device_type,
            "is_on": d.is_on,
            "is_online": d.is_online,
            "state_payload": d.state_payload,
        }
        for d in devices
    ]

    recent_rows = list(
        db.scalars(
            select(VoiceTurn)
            .where(VoiceTurn.session_id == session.id, VoiceTurn.user_id == user_id)
            .order_by(desc(VoiceTurn.created_at))
            .limit(4)
        )
    )
    recent_turns = [
        {"user": t.user_utterance, "assistant": t.assistant_reply, "lang": t.detected_language}
        for t in reversed(recent_rows)
    ]

    context_state = dict(session.context_state or {})
    resolved_context = resolve_conversational_context(normalized_utterance, context_state, rooms_snap)
    weather = await fetch_outdoor_weather()

    # Step 3: Stage 4 Smart Home Tool Router (Guardrails, Parameters, Batch, Scenes, Status)
    tool_outcome = await route_smart_home_tools(
        db,
        user_id=user_id,
        raw_utterance=raw_utterance,
        normalized_utterance=normalized_utterance,
        response_language=response_language,
        context_state=context_state,
        resolved_context=resolved_context,
        rooms=rooms,
        devices=devices,
        mqtt_publisher=mqtt_bridge,
    )

    if tool_outcome.handled:
        resolved_context = dict(tool_outcome.resolved_context)
        proposed_actions = tool_outcome.proposed_actions
        final_intent = tool_outcome.intent
        llm_provider = "ziva_tool_router"
        used_remote_llm = False
        if tool_outcome.reply_override is not None:
            reply_text = tool_outcome.reply_override
        else:
            reply_text = _localize_reply(
                lang=response_language,
                intent=final_intent,
                actions=proposed_actions,
                devices=devices_snap,
                weather=weather,
                rooms=rooms_snap,
            )
    else:
        # Step 3b: Multilingual LLM / Deterministic Adapter for general/weather/open queries
        llm_res = await get_voice_llm_adapter().generate_turn(
            user_utterance=raw_utterance,
            normalized_utterance=normalized_utterance,
            response_language=response_language,
            code_switched=code_switched,
            rooms=rooms_snap,
            devices=devices_snap,
            context_state=context_state,
            recent_turns=recent_turns,
            weather=weather,
            resolved_context=resolved_context,
        )
        proposed_actions = llm_res.proposed_actions
        final_intent = llm_res.intent
        reply_text = llm_res.reply_text
        llm_provider = llm_res.provider
        used_remote_llm = llm_res.used_remote_llm

    # Step 4: Validate and execute proposed device actions strictly against user-owned devices
    actions_executed: list[dict[str, Any]] = []
    for act in proposed_actions:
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
                "state_payload": updated.state_payload,
            }
        )

    # Step 5: Update session memory context (including pending guardrails)
    next_context = dict(context_state)
    next_context["last_language"] = detected_language
    next_context["last_intent"] = final_intent

    if tool_outcome.clear_pending_confirmation:
        next_context.pop("pending_confirmation", None)
    if tool_outcome.pending_confirmation is not None:
        next_context["pending_confirmation"] = tool_outcome.pending_confirmation

    if tool_outcome.clear_pending_clarification:
        next_context.pop("pending_clarification", None)
    if tool_outcome.pending_clarification is not None:
        next_context["pending_clarification"] = tool_outcome.pending_clarification

    if actions_executed:
        last_act = actions_executed[-1]
        r_obj = room_map.get(int(last_act["room_id"]))
        next_context["last_device_id"] = last_act["device_id"]
        next_context["last_device_name"] = last_act["device_name"]
        next_context["last_device_type"] = last_act["device_type"]
        if r_obj is not None:
            next_context["last_room_id"] = r_obj.id
            next_context["last_room_name"] = r_obj.name
    elif "explicit_room_id" in resolved_context:
        next_context["last_room_id"] = resolved_context["explicit_room_id"]
        next_context["last_room_name"] = resolved_context["explicit_room_name"]

    session.context_state = next_context
    session.last_activity_at = datetime.now(UTC)

    # Step 6: Optional TTS audio synthesis
    tts_provider = "none"
    tts_audio_b64: str | None = None
    tts_mime: str | None = None
    if include_tts and reply_text:
        tts_res = await get_tts_adapter().synthesize(reply_text, language=response_language)
        tts_provider = tts_res.provider
        tts_audio_b64 = tts_res.audio_base64
        tts_mime = tts_res.mime_type if tts_audio_b64 else None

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
        "assistant_reply": reply_text,
        "llm_provider": llm_provider,
        "used_remote_llm": used_remote_llm,
        "tts_provider": tts_provider,
        "tts_audio_base64": tts_audio_b64,
        "tts_mime_type": tts_mime,
        "audio_retained": False,
        "latency_ms": latency_ms,
        "created_at": turn.created_at,
    }
