"""Authentication endpoints: register, login, logout, and profile."""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from app.models import User
from app.schemas import TokenResponse, UserLogin, UserRead, UserRegister

router = APIRouter(prefix="/auth", tags=["Auth"])
security_log = logging.getLogger("ziva.security")

_AUTH_RATE_LOCK = threading.Lock()
_AUTH_ATTEMPTS: dict[str, deque[float]] = defaultdict(deque)


def _check_auth_rate_limit(key: str, *, limit: int = 10, window_seconds: float = 60.0) -> None:
    now = time.monotonic()
    with _AUTH_RATE_LOCK:
        bucket = _AUTH_ATTEMPTS[key]
        while bucket and (now - bucket[0]) > window_seconds:
            bucket.popleft()
        if len(bucket) >= limit:
            security_log.warning("auth_rate_limited key=%s", key)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many authentication attempts. Please wait a minute and retry.",
            )


def _record_auth_attempt(key: str) -> None:
    with _AUTH_RATE_LOCK:
        _AUTH_ATTEMPTS[key].append(time.monotonic())


def reset_auth_rate_limits() -> None:
    with _AUTH_RATE_LOCK:
        _AUTH_ATTEMPTS.clear()


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegister, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    client_ip = request.client.host if request.client else "unknown"
    _check_auth_rate_limit(f"reg:{client_ip}", limit=100)
    _record_auth_attempt(f"reg:{client_ip}")
    existing = db.scalar(select(User).where(User.email == payload.email.lower()))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role="admin",
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    security_log.info("auth_register user_id=%s", user.id)
    token = create_access_token(user.id, {"email": user.email, "role": user.role})
    return TokenResponse(access_token=token, user=UserRead.model_validate(user))


@router.post("/login", response_model=TokenResponse)
def login(payload: UserLogin, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"login:{client_ip}:{payload.email.lower()}"
    _check_auth_rate_limit(rate_key, limit=10)
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None or not verify_password(payload.password, user.hashed_password):
        _record_auth_attempt(rate_key)
        security_log.warning("auth_login_failed email=%s ip=%s", payload.email.lower(), client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        _record_auth_attempt(rate_key)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated.",
        )
    security_log.info("auth_login_success user_id=%s", user.id)
    token = create_access_token(user.id, {"email": user.email, "role": user.role})
    return TokenResponse(access_token=token, user=UserRead.model_validate(user))


@router.get("/me", response_model=UserRead)
def me(current_user: User = Depends(get_current_user)) -> UserRead:
    return UserRead.model_validate(current_user)
