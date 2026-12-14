"""Room management CRUD endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_room
from app.core.database import get_db
from app.models import HouseholdMember, Room, User
from app.schemas import RoomCreate, RoomRead, RoomUpdate

router = APIRouter(prefix="/rooms", tags=["Rooms"])


@router.get("", response_model=list[RoomRead])
def list_rooms(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Room]:
    member_households = list(
        db.scalars(
            select(HouseholdMember.household_id).where(HouseholdMember.user_id == current_user.id)
        )
    )
    condition = (
        or_(Room.user_id == current_user.id, Room.household_id.in_(member_households))
        if member_households
        else (Room.user_id == current_user.id)
    )
    return list(db.scalars(select(Room).where(condition).order_by(Room.id.asc())))


@router.post("", response_model=RoomRead, status_code=status.HTTP_201_CREATED)
def create_room(
    payload: RoomCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Room:
    room = Room(user_id=current_user.id, **payload.model_dump())
    db.add(room)
    db.commit()
    db.refresh(room)
    return room


@router.patch("/{room_id}", response_model=RoomRead)
def update_room(
    room_id: int,
    payload: RoomUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Room:
    room = get_owned_room(room_id, current_user, db)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(room, field, value)
    db.commit()
    db.refresh(room)
    return room


@router.delete("/{room_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_room(
    room_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    room = get_owned_room(room_id, current_user, db)
    db.delete(room)
    db.commit()
