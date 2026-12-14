"""Household and multi-user shared room management endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_room
from app.core.database import get_db
from app.models import Household, HouseholdMember, Room, User

router = APIRouter(prefix="/households", tags=["Households"])


class HouseholdCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class HouseholdMemberAdd(BaseModel):
    email: EmailStr
    role: Literal["admin", "member", "guest"] = "member"


class HouseholdMemberRoleUpdate(BaseModel):
    role: Literal["admin", "member", "guest"]


class HouseholdMemberRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    household_id: int
    user_id: int
    role: str
    email: str | None = None
    full_name: str | None = None
    created_at: datetime


class HouseholdRead(BaseModel):
    id: int
    name: str
    owner_id: int
    my_role: str
    members: list[HouseholdMemberRead]
    shared_room_ids: list[int]
    created_at: datetime


def _serialize_household(db: Session, household: Household, my_role: str) -> HouseholdRead:
    members = list(
        db.scalars(
            select(HouseholdMember)
            .where(HouseholdMember.household_id == household.id)
            .order_by(HouseholdMember.id.asc())
        )
    )
    member_reads: list[HouseholdMemberRead] = []
    for m in members:
        u = db.get(User, m.user_id)
        member_reads.append(
            HouseholdMemberRead(
                id=m.id,
                household_id=m.household_id,
                user_id=m.user_id,
                role=m.role,
                email=u.email if u else None,
                full_name=u.full_name if u else None,
                created_at=m.created_at,
            )
        )
    room_ids = [
        r.id
        for r in db.scalars(select(Room).where(Room.household_id == household.id).order_by(Room.id.asc()))
    ]
    return HouseholdRead(
        id=household.id,
        name=household.name,
        owner_id=household.owner_id,
        my_role=my_role,
        members=member_reads,
        shared_room_ids=room_ids,
        created_at=household.created_at,
    )


def _require_household_role(
    db: Session, *, household_id: int, user_id: int, allowed_roles: set[str]
) -> tuple[Household, HouseholdMember]:
    household = db.get(Household, household_id)
    if household is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Household not found.")
    membership = db.scalar(
        select(HouseholdMember).where(
            HouseholdMember.household_id == household_id,
            HouseholdMember.user_id == user_id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Household not found.")
    if membership.role not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient household role permissions.",
        )
    return household, membership


@router.get("", response_model=list[HouseholdRead])
def list_households(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[HouseholdRead]:
    memberships = list(
        db.scalars(
            select(HouseholdMember).where(HouseholdMember.user_id == current_user.id)
        )
    )
    results: list[HouseholdRead] = []
    for m in memberships:
        h = db.get(Household, m.household_id)
        if h is not None:
            results.append(_serialize_household(db, h, m.role))
    return results


@router.post("", response_model=HouseholdRead, status_code=status.HTTP_201_CREATED)
def create_household(
    payload: HouseholdCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HouseholdRead:
    household = Household(name=payload.name.strip(), owner_id=current_user.id)
    db.add(household)
    db.flush()
    owner_member = HouseholdMember(
        household_id=household.id,
        user_id=current_user.id,
        role="owner",
    )
    db.add(owner_member)
    db.commit()
    db.refresh(household)
    return _serialize_household(db, household, "owner")


@router.post("/{household_id}/members", response_model=HouseholdRead, status_code=status.HTTP_201_CREATED)
def add_household_member(
    household_id: int,
    payload: HouseholdMemberAdd,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HouseholdRead:
    household, actor = _require_household_role(
        db, household_id=household_id, user_id=current_user.id, allowed_roles={"owner", "admin"}
    )
    target = db.scalar(select(User).where(func.lower(User.email) == payload.email.lower()))
    if target is None or not target.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active Ziva user found with that email.",
        )
    existing = db.scalar(
        select(HouseholdMember).where(
            HouseholdMember.household_id == household_id,
            HouseholdMember.user_id == target.id,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already a member of this household.",
        )
    db.add(HouseholdMember(household_id=household_id, user_id=target.id, role=payload.role))
    db.commit()
    return _serialize_household(db, household, actor.role)


@router.patch("/{household_id}/members/{member_id}", response_model=HouseholdRead)
def update_household_member_role(
    household_id: int,
    member_id: int,
    payload: HouseholdMemberRoleUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HouseholdRead:
    household, actor = _require_household_role(
        db, household_id=household_id, user_id=current_user.id, allowed_roles={"owner", "admin"}
    )
    target = db.scalar(
        select(HouseholdMember).where(
            HouseholdMember.id == member_id,
            HouseholdMember.household_id == household_id,
        )
    )
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found.")
    if target.role == "owner":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot change role of the household owner.",
        )
    target.role = payload.role
    db.commit()
    return _serialize_household(db, household, actor.role)


@router.delete("/{household_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_household_member(
    household_id: int,
    member_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    _require_household_role(
        db, household_id=household_id, user_id=current_user.id, allowed_roles={"owner", "admin"}
    )
    target = db.scalar(
        select(HouseholdMember).where(
            HouseholdMember.id == member_id,
            HouseholdMember.household_id == household_id,
        )
    )
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found.")
    if target.role == "owner":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot remove the household owner.",
        )
    db.delete(target)
    db.commit()


@router.post("/{household_id}/rooms/{room_id}", response_model=HouseholdRead)
def share_room_with_household(
    household_id: int,
    room_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HouseholdRead:
    household, actor = _require_household_role(
        db, household_id=household_id, user_id=current_user.id, allowed_roles={"owner", "admin"}
    )
    room = get_owned_room(room_id, current_user, db)
    if room.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the room owner can share this room with a household.",
        )
    room.household_id = household_id
    db.commit()
    return _serialize_household(db, household, actor.role)
