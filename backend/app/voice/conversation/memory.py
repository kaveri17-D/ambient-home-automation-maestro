"""Multi-turn multilingual conversation memory and coreference resolution for Ziva."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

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
    if explicit_room is None and has_explicit_device and context_state.get("last_room_id"):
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
    """Delegate unified Stage 3/4/5 conversation turns to the Ziva Stage 5 ConversationEngine."""
    from app.ai.conversation_engine import run_ai_conversation_turn

    return await run_ai_conversation_turn(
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
    )
