"""User-scoped REST API endpoints for Ziva durable long-term memories."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import User
from app.services.memory_service import (
    delete_memory,
    list_memories,
    retrieve_relevant_memories,
    save_or_update_memory,
    update_memory_by_id,
)

router = APIRouter(prefix="/memories", tags=["Ziva Memory"])


class MemoryCreate(BaseModel):
    category: Literal["preference", "household", "device", "routine", "date", "fact"] = "preference"
    memory_key: str = Field(min_length=2, max_length=160)
    content: str = Field(min_length=2, max_length=2000)
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class MemoryUpdate(BaseModel):
    category: Literal["preference", "household", "device", "routine", "date", "fact"] | None = None
    content: str | None = Field(default=None, min_length=2, max_length=2000)
    metadata_json: dict[str, Any] | None = None


class MemoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    category: str
    memory_key: str
    content: str
    metadata_json: dict[str, Any]
    confidence: float
    last_accessed_at: datetime | None
    created_at: datetime
    updated_at: datetime


@router.get("", response_model=list[MemoryRead])
def get_user_memories(
    category: str | None = Query(default=None),
    q: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Any]:
    if q and q.strip():
        return retrieve_relevant_memories(db, user_id=current_user.id, query=q.strip(), limit=20)
    return list_memories(db, user_id=current_user.id, category=category)


@router.post("", response_model=MemoryRead, status_code=status.HTTP_201_CREATED)
def create_or_upsert_user_memory(
    payload: MemoryCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    row, _ = save_or_update_memory(
        db,
        user_id=current_user.id,
        category=payload.category,
        memory_key=payload.memory_key,
        content=payload.content,
        metadata_json=payload.metadata_json,
        confidence=payload.confidence,
    )
    return row


@router.patch("/{memory_id}", response_model=MemoryRead)
def patch_user_memory(
    memory_id: int,
    payload: MemoryUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    row = update_memory_by_id(
        db,
        user_id=current_user.id,
        memory_id=memory_id,
        content=payload.content,
        category=payload.category,
        metadata_json=payload.metadata_json,
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found.")
    return row


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_user_memory(
    memory_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    if not delete_memory(db, user_id=current_user.id, memory_id=memory_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found.")
