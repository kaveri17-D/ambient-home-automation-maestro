"""User-scoped durable long-term memory service for Ziva."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models import UserMemory

VALID_MEMORY_CATEGORIES = frozenset(
    {"preference", "household", "device", "routine", "date", "fact"}
)


def normalize_memory_key(raw_key: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\u0900-\u097F]+", "_", raw_key.strip().lower()).strip("_")
    return (cleaned or "general_memory")[:160]


def save_or_update_memory(
    db: Session,
    *,
    user_id: int,
    memory_key: str,
    content: str,
    category: str = "preference",
    metadata_json: dict[str, Any] | None = None,
    confidence: float = 1.0,
) -> tuple[UserMemory, bool]:
    """Upsert a durable memory scoped strictly to `user_id`. Returns `(memory, created)`."""
    norm_key = normalize_memory_key(memory_key)
    safe_category = category if category in VALID_MEMORY_CATEGORIES else "fact"
    safe_content = content.strip()[:2000]
    safe_meta = dict(metadata_json or {})

    existing = db.scalar(
        select(UserMemory).where(
            UserMemory.user_id == user_id,
            UserMemory.memory_key == norm_key,
        )
    )
    if existing is not None:
        existing.category = safe_category
        existing.content = safe_content
        if safe_meta:
            merged = dict(existing.metadata_json or {})
            merged.update(safe_meta)
            existing.metadata_json = merged
        existing.confidence = max(0.0, min(1.0, float(confidence)))
        existing.updated_at = datetime.now(UTC)
        db.commit()
        db.refresh(existing)
        return existing, False

    row = UserMemory(
        user_id=user_id,
        category=safe_category,
        memory_key=norm_key,
        content=safe_content,
        metadata_json=safe_meta,
        confidence=max(0.0, min(1.0, float(confidence))),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, True


def list_memories(
    db: Session,
    *,
    user_id: int,
    category: str | None = None,
    limit: int = 50,
) -> list[UserMemory]:
    stmt = select(UserMemory).where(UserMemory.user_id == user_id)
    if category and category in VALID_MEMORY_CATEGORIES:
        stmt = stmt.where(UserMemory.category == category)
    stmt = stmt.order_by(desc(UserMemory.updated_at), desc(UserMemory.id)).limit(limit)
    return list(db.scalars(stmt))


def retrieve_relevant_memories(
    db: Session,
    *,
    user_id: int,
    query: str,
    limit: int = 6,
) -> list[UserMemory]:
    """Score and retrieve user-owned memories relevant to `query`."""
    rows = list_memories(db, user_id=user_id, limit=100)
    if not rows:
        return []

    q_tokens = set(re.findall(r"[a-z0-9\u0900-\u097F]+", query.lower()))
    # Map common intent aliases so "usual fan setting" matches "bedroom fan speed 2"
    if "usual" in q_tokens or "preferred" in q_tokens or "preference" in q_tokens or "saved" in q_tokens:
        q_tokens.update({"prefer", "preference", "speed", "brightness", "temperature", "setting"})

    now = datetime.now(UTC)
    scored: list[tuple[float, UserMemory]] = []
    for row in rows:
        haystack = f"{row.memory_key} {row.content} {row.category} {row.metadata_json}".lower()
        row_tokens = set(re.findall(r"[a-z0-9\u0900-\u097F]+", haystack))
        overlap = len(q_tokens & row_tokens)
        cat_bonus = 0.5 if row.category in {"preference", "device", "routine"} else 0.2
        age_hours = 0.0
        if row.updated_at is not None:
            updated = row.updated_at if row.updated_at.tzinfo else row.updated_at.replace(tzinfo=UTC)
            age_hours = max(0.0, (now - updated).total_seconds() / 3600.0)
        recency = 1.0 / (1.0 + age_hours / 168.0)
        score = overlap * 2.0 + cat_bonus + recency * row.confidence
        scored.append((score, row))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    top = [row for _, row in scored[:limit]]
    for row in top:
        row.last_accessed_at = now
    db.commit()
    return top


def update_memory_by_id(
    db: Session,
    *,
    user_id: int,
    memory_id: int,
    content: str | None = None,
    category: str | None = None,
    metadata_json: dict[str, Any] | None = None,
) -> UserMemory | None:
    row = db.scalar(
        select(UserMemory).where(UserMemory.id == memory_id, UserMemory.user_id == user_id)
    )
    if row is None:
        return None
    if content is not None and content.strip():
        row.content = content.strip()[:2000]
    if category is not None and category in VALID_MEMORY_CATEGORIES:
        row.category = category
    if metadata_json is not None:
        row.metadata_json = dict(metadata_json)
    row.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(row)
    return row


def delete_memory(
    db: Session,
    *,
    user_id: int,
    memory_id: int | None = None,
    memory_key: str | None = None,
) -> bool:
    row: UserMemory | None = None
    if memory_id is not None:
        row = db.scalar(
            select(UserMemory).where(UserMemory.id == memory_id, UserMemory.user_id == user_id)
        )
    elif memory_key:
        norm = normalize_memory_key(memory_key)
        row = db.scalar(
            select(UserMemory).where(
                UserMemory.memory_key == norm, UserMemory.user_id == user_id
            )
        )
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True
