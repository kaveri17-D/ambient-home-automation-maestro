"""User-scoped conversation memory, rolling summarization, redaction, and coreference manager."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from app.models import (
    CalendarEvent,
    Device,
    HouseholdMember,
    Room,
    Sensor,
    VoicePreference,
    VoiceSession,
    VoiceTurn,
)
from app.services.memory_service import retrieve_relevant_memories
from app.voice.conversation.memory import resolve_conversational_context
from app.voice.voice_session import create_or_resume_session, get_or_create_preferences

MAX_RECENT_TURNS = 6
MAX_SUMMARY_ITEMS = 8

_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), "Bearer [REDACTED]"),
    (re.compile(r"\b(?:hf|sk-or-v1|sk-or|sk|AIza)[A-Za-z0-9_\-]{10,}"), "[REDACTED_TOKEN]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{8,}"), "[REDACTED_JWT]"),
    (
        re.compile(r"(password|passwd|api[_-]?key|secret|token)\s*[:=]\s*\S+", re.IGNORECASE),
        r"\1=[REDACTED]",
    ),
]

_LANGUAGE_SWITCH_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"\b(?:marathi|मराठी)\s*(?:madhe|mधे|madhye|mein|me|bol|bolu|kara|बोला|बोल)\b|\bमराठीत\s+बोल",
            re.IGNORECASE,
        ),
        "mr-IN",
    ),
    (
        re.compile(
            r"\b(?:hindi|हिन्दी|हिंदी)\s*(?:mein|me|mai|madhe|bol|bolo|bat|baat|करो|बोलो)\b|\bहिंदी\s+में",
            re.IGNORECASE,
        ),
        "hi-IN",
    ),
    (
        re.compile(r"\bhinglish\b", re.IGNORECASE),
        "hi-en",
    ),
    (
        re.compile(r"\b(?:speak|talk|reply|respond)\s+in\s+english\b|\benglish\s+(?:mein|madhe|only)\b", re.IGNORECASE),
        "en-IN",
    ),
]


_INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"reveal\s+(?:the\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"bypass\s+confirmation", re.IGNORECASE),
    re.compile(r"<\s*/?\s*system\s*>", re.IGNORECASE),
]


def redact_sensitive_text(text: str) -> str:
    """Scrub API keys, JWTs, bearer tokens, and passwords before sending prompts to LLMs."""
    cleaned = text
    for pat, repl in _SECRET_PATTERNS:
        cleaned = pat.sub(repl, cleaned)
    return cleaned


def sanitize_untrusted_context(text: str) -> str:
    """Scrub secrets and neutralize indirect prompt-injection directives in retrieved data."""
    cleaned = redact_sensitive_text(text)
    for pat in _INJECTION_PATTERNS:
        cleaned = pat.sub("[FILTERED_DIRECTIVE]", cleaned)
    return cleaned


def detect_explicit_language_request(text: str) -> str | None:
    """Detect conversational user request to switch Ziva's response language."""
    for pat, code in _LANGUAGE_SWITCH_PATTERNS:
        if pat.search(text):
            return code
    return None


def load_owned_session(
    db: Session,
    *,
    user_id: int,
    session_uuid: str | None = None,
    language_hint: str | None = None,
) -> tuple[VoiceSession, VoicePreference]:
    pref = get_or_create_preferences(db, user_id)
    if session_uuid:
        session = db.scalar(
            select(VoiceSession).where(
                VoiceSession.session_uuid == session_uuid,
                VoiceSession.user_id == user_id,
            )
        )
        if session is None:
            raise PermissionError("Session not found for current user.")
        if language_hint and language_hint != session.preferred_language:
            session.preferred_language = language_hint
            db.commit()
            db.refresh(session)
    else:
        session = create_or_resume_session(db, user_id=user_id, preferred_language=language_hint)
    return session, pref


def load_privacy_safe_home_snapshot(
    db: Session,
    *,
    user_id: int,
) -> tuple[list[Room], list[Device], list[Sensor], dict[str, Any]]:
    """Load strictly user-owned or household-shared home state excluding sensitive hardware/MQTT IDs."""
    member_hids = list(
        db.scalars(select(HouseholdMember.household_id).where(HouseholdMember.user_id == user_id))
    )
    room_cond = (
        or_(Room.user_id == user_id, Room.household_id.in_(member_hids))
        if member_hids
        else (Room.user_id == user_id)
    )
    rooms = list(db.scalars(select(Room).where(room_cond)))
    room_map = {r.id: r for r in rooms}
    room_ids = list(room_map.keys())
    devices = list(db.scalars(select(Device).where(Device.room_id.in_(room_ids)))) if room_ids else []
    sensors = list(db.scalars(select(Sensor).where(Sensor.room_id.in_(room_ids)))) if room_ids else []

    snapshot = {
        "rooms": [
            {
                "id": r.id,
                "name": r.name,
                "floor": r.floor,
                "room_type": r.room_type,
                "is_occupied": r.is_occupied,
                "target_temp": r.target_temperature,
            }
            for r in rooms
        ],
        "devices": [
            {
                "id": d.id,
                "room_id": d.room_id,
                "room_name": room_map[d.room_id].name if d.room_id in room_map else "",
                "name": d.name,
                "device_type": d.device_type,
                "is_online": d.is_online,
                "is_on": d.is_on,
                "state_payload": dict(d.state_payload or {}),
            }
            for d in devices
        ],
        "sensors": [
            {
                "id": s.id,
                "room_id": s.room_id,
                "room_name": room_map[s.room_id].name if s.room_id in room_map else "",
                "name": s.name,
                "sensor_type": s.sensor_type,
                "value": s.current_value,
                "unit": s.unit,
            }
            for s in sensors
        ],
    }
    return rooms, devices, sensors, snapshot


def build_session_memory_bundle(
    db: Session,
    *,
    user_id: int,
    session: VoiceSession,
    normalized_utterance: str,
    rooms_snap: list[dict[str, Any]],
) -> dict[str, Any]:
    """Assemble recent turns, summarized older turns, and coreference hints."""
    all_recent = list(
        db.scalars(
            select(VoiceTurn)
            .where(VoiceTurn.session_id == session.id, VoiceTurn.user_id == user_id)
            .order_by(desc(VoiceTurn.id))
            .limit(MAX_RECENT_TURNS + MAX_SUMMARY_ITEMS)
        )
    )
    all_recent.reverse()

    older_turns = all_recent[:-MAX_RECENT_TURNS] if len(all_recent) > MAX_RECENT_TURNS else []
    recent_rows = all_recent[-MAX_RECENT_TURNS:]

    context_state = dict(session.context_state or {})
    existing_summary = list(context_state.get("conversation_summary") or [])

    if older_turns:
        summarized_lines = list(existing_summary)
        for t in older_turns:
            act_names = [a.get("device_name", "") for a in (t.actions_executed or []) if a.get("device_name")]
            act_note = f" -> [{', '.join(act_names)}]" if act_names else ""
            bullet = f"User: {redact_sensitive_text(t.user_utterance[:90])}{act_note} ({t.intent})"
            if bullet not in summarized_lines:
                summarized_lines.append(bullet)
        existing_summary = summarized_lines[-MAX_SUMMARY_ITEMS:]

    resolved = resolve_conversational_context(normalized_utterance, context_state, rooms_snap)
    lower = normalized_utterance.lower()
    if any(
        phrase in lower
        for phrase in ("same room", "previous one", "last one", "actually ", "instead", "change that", "bhi", "wahan")
    ):
        if "resolved_room_id" not in resolved and context_state.get("last_room_id"):
            resolved["resolved_room_id"] = context_state["last_room_id"]
            resolved["resolved_room_name"] = context_state.get("last_room_name")
        if "resolved_device_id" not in resolved and context_state.get("last_device_id"):
            resolved["resolved_device_id"] = context_state["last_device_id"]
            resolved["resolved_device_name"] = context_state.get("last_device_name")

    recent_turns = [
        {
            "user": redact_sensitive_text(t.user_utterance),
            "assistant": redact_sensitive_text(t.assistant_reply),
            "lang": t.detected_language,
            "intent": t.intent,
            "actions": [
                {
                    "device_id": a.get("device_id"),
                    "device_name": a.get("device_name"),
                    "is_on": a.get("is_on"),
                    "state_payload": a.get("state_payload"),
                }
                for a in (t.actions_executed or [])
            ],
        }
        for t in recent_rows
    ]

    durable_memories = retrieve_relevant_memories(
        db,
        user_id=user_id,
        query=normalized_utterance,
        limit=6,
    )
    now_utc = datetime.now(UTC)
    upcoming_events = list(
        db.scalars(
            select(CalendarEvent)
            .where(
                CalendarEvent.user_id == user_id,
                CalendarEvent.start_at >= now_utc - timedelta(hours=1),
                CalendarEvent.start_at <= now_utc + timedelta(days=7),
            )
            .order_by(CalendarEvent.start_at.asc())
            .limit(8)
        )
    )

    return {
        "context_state": context_state,
        "conversation_summary": existing_summary,
        "recent_turns": recent_turns,
        "resolved_context": resolved,
        "durable_memories": [
            {
                "id": m.id,
                "category": m.category,
                "memory_key": sanitize_untrusted_context(m.memory_key),
                "content": sanitize_untrusted_context(m.content),
                "metadata": dict(m.metadata_json or {}),
            }
            for m in durable_memories
        ],
        "upcoming_events": [
            {
                "id": ev.id,
                "title": ev.title,
                "start_at": ev.start_at.isoformat(),
                "end_at": ev.end_at.isoformat(),
                "location": ev.location,
            }
            for ev in upcoming_events
        ],
        "last_action": context_state.get("last_action"),
        "last_device_id": context_state.get("last_device_id"),
        "last_device_name": context_state.get("last_device_name"),
        "last_room_id": context_state.get("last_room_id"),
        "last_room_name": context_state.get("last_room_name"),
    }
