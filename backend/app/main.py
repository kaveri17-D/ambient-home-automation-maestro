"""FastAPI application entrypoint for Ambient Home Automation Maestro."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.database import check_database_health, get_db, init_serverless_database
from app.core.logging import set_correlation_id, setup_logging
from app.core.redis_client import redis_manager
from app.core.security import decode_access_token
from app.core.ws_manager import ws_manager
from app.iot.mqtt_bridge import mqtt_bridge
from app.iot.simulator import iot_simulator
from app.models import User
from app.voice.audio_capture.processor import AudioValidationError
from app.voice.conversation.memory import process_voice_chat_turn
from app.voice.speech_recognition.asr_adapter import get_effective_asr_label
from app.voice.voice_session import (
    create_or_resume_session,
    transcribe_speech_pipeline,
    voice_ws_manager,
)

setup_logging()
settings = get_settings()


async def _local_scheduler_loop() -> None:
    """Periodic scheduler tick for local/self-hosted deployments (disabled on Vercel)."""
    from app.core.database import SessionLocal
    from app.services.scheduler_service import process_due_scheduled_actions, process_due_timers

    while True:
        try:
            with SessionLocal() as db:
                await process_due_scheduled_actions(db)
                await process_due_timers(db)
        except Exception as exc:
            logging.getLogger("ambient.scheduler").warning("Scheduler loop tick error: %s", exc)
        await asyncio.sleep(5.0)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_startup()
    scheduler_task: asyncio.Task[None] | None = None
    if settings.is_vercel:
        init_serverless_database()
        if "localhost" not in settings.REDIS_URL and "127.0.0.1" not in settings.REDIS_URL:
            await redis_manager.connect()
    else:
        await redis_manager.connect()
        await mqtt_bridge.start()
        await iot_simulator.start()
        scheduler_task = asyncio.create_task(_local_scheduler_loop())
    try:
        yield
    finally:
        if scheduler_task is not None:
            scheduler_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await scheduler_task
        if not settings.is_vercel:
            await iot_simulator.stop()
            await mqtt_bridge.stop()
        await redis_manager.disconnect()


app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    description="AI-powered Multi-Agent Smart Home Operating System & IoT Maestro",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def correlation_id_middleware(request: Any, call_next: Any) -> Any:
    cid = set_correlation_id(request.headers.get("X-Correlation-ID"))
    response = await call_next(request)
    response.headers["X-Correlation-ID"] = cid
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if str(request.url.path).startswith("/api/v1/auth"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/health", tags=["System"])
async def health_check() -> dict[str, Any]:
    db_ok = check_database_health()
    redis_ok = await redis_manager.ping()
    redis_status = redis_manager.health_label() if redis_ok else "fallback_memory"
    mqtt_host = (settings.MQTT_BROKER_HOST or "").strip().lower()
    if not mqtt_bridge.is_connected:
        mqtt_status = "disconnected"
    elif mqtt_host in {"localhost", "127.0.0.1", "::1", ""}:
        mqtt_status = "local_connected"
    else:
        mqtt_status = "managed_connected"
    effective_asr = get_effective_asr_label()
    return {
        "status": "ok" if db_ok else "degraded",
        "environment": settings.ENVIRONMENT,
        "services": {
            "database": "connected" if db_ok else "disconnected",
            "redis": redis_status,
            "mqtt": mqtt_status,
            "simulator": "running" if iot_simulator.is_enabled else "stopped",
            "ai_gemini": "configured" if settings.gemini_configured else "fallback_deterministic",
            "ai_primary_provider": settings.AI_PRIMARY_PROVIDER,
            "ziva_voice": settings.VOICE_MODE if settings.VOICE_ENABLED else "disabled",
            "ziva_asr": effective_asr,
        },
        "websocket_clients": ws_manager.active_count,
        "voice_websocket_clients": voice_ws_manager.active_count,
    }


@app.get("/ready", tags=["System"])
async def readiness_check() -> dict[str, Any]:
    db_ok = check_database_health()
    return {
        "ready": db_ok,
        "database": "connected" if db_ok else "disconnected",
        "serverless": settings.is_vercel,
    }


@app.get("/metrics", tags=["System"])
async def system_metrics() -> dict[str, Any]:
    from app.hardware.manager import hardware_manager

    return {
        "websocket_clients": ws_manager.active_count,
        "voice_websocket_clients": voice_ws_manager.active_count,
        "active_hardware_adapters": len(hardware_manager._adapters),
        "simulator_enabled": iot_simulator.is_enabled,
        "mqtt_connected": mqtt_bridge.is_connected,
    }


def _extract_ws_token(websocket: WebSocket) -> tuple[str | None, str | None]:
    """Extract JWT from Authorization header or Sec-WebSocket-Protocol (`ziva.bearer`, <jwt>).

    Avoids URL query-parameter JWT exposure in server/proxy/browser logs.
    """
    auth_header = websocket.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header.split(" ", 1)[1].strip(), None

    raw_proto = websocket.headers.get("sec-websocket-protocol", "")
    protocols = [p.strip() for p in raw_proto.split(",") if p.strip()]
    if len(protocols) >= 2 and protocols[0] == "ziva.bearer":
        return protocols[1], "ziva.bearer"
    for proto in protocols:
        if proto.startswith("ziva.bearer."):
            return proto[len("ziva.bearer.") :], proto
    return None, None


def _authenticate_ws_user(websocket: WebSocket, db: Session) -> tuple[User | None, str | None]:
    token, accepted_subprotocol = _extract_ws_token(websocket)
    if not token:
        return None, None
    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except Exception:
        return None, None
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        return None, None
    return user, accepted_subprotocol


@app.websocket("/ws/live")
async def live_websocket(
    websocket: WebSocket,
    db: Session = Depends(get_db),
) -> None:
    user, accepted_subprotocol = _authenticate_ws_user(websocket, db)
    if user is None:
        await websocket.close(code=1008)
        return

    await ws_manager.connect(websocket, user_id=user.id, subprotocol=accepted_subprotocol)
    try:
        await websocket.send_json(
            {
                "type": "simulator_status",
                "data": iot_simulator.get_status(user_id=user.id),
            }
        )
        while True:
            msg = await websocket.receive_text()
            if msg.strip().lower() == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)


_WS_VOICE_IDEMPOTENCY: dict[tuple[int, str], tuple[float, dict[str, Any]]] = {}
_WS_MAX_TEXT_FRAME_BYTES = 131072
_WS_RATE_WINDOW_SECONDS = 10.0
_WS_RATE_MAX_MSGS = 25


@app.websocket("/ws/voice")
async def voice_websocket(
    websocket: WebSocket,
    db: Session = Depends(get_db),
) -> None:
    if not settings.VOICE_ENABLED:
        await websocket.close(code=1013)
        return
    user, accepted_subprotocol = _authenticate_ws_user(websocket, db)
    if user is None:
        await websocket.close(code=1008)
        return

    await voice_ws_manager.connect(websocket, user_id=user.id, subprotocol=accepted_subprotocol)
    session = create_or_resume_session(db, user_id=user.id)
    active_session_uuid = session.session_uuid
    audio_buffer = bytearray()
    msg_timestamps: list[float] = []

    try:
        await voice_ws_manager.send_to_user(
            user.id,
            "voice_session_ready",
            {
                "session_uuid": active_session_uuid,
                "operating_mode": session.operating_mode,
                "preferred_language": session.preferred_language,
                "wake_word": settings.VOICE_WAKE_PHRASE,
                "audio_retained": False,
            },
        )
        while True:
            frame_msg = await websocket.receive()
            if frame_msg.get("type") == "websocket.disconnect":
                break

            if frame_msg.get("bytes") is not None:
                chunk = frame_msg["bytes"]
                if len(audio_buffer) + len(chunk) > settings.VOICE_MAX_AUDIO_BYTES:
                    audio_buffer.clear()
                    await voice_ws_manager.send_to_user(
                        user.id,
                        "voice_error",
                        {"detail": "Streamed audio buffer exceeded limit and was cleared."},
                    )
                    continue
                audio_buffer.extend(chunk)
                await voice_ws_manager.send_to_user(
                    user.id,
                    "vad_status",
                    {"buffered_bytes": len(audio_buffer), "speech_detected": len(chunk) > 0},
                )
                continue

            raw_text = frame_msg.get("text")
            if not raw_text:
                continue
            now_mono = time.monotonic()
            msg_timestamps = [t for t in msg_timestamps if now_mono - t < _WS_RATE_WINDOW_SECONDS]
            if len(msg_timestamps) >= _WS_RATE_MAX_MSGS:
                await voice_ws_manager.send_to_user(
                    user.id, "voice_error", {"detail": "Voice WebSocket rate limit exceeded. Slow down."}
                )
                continue
            msg_timestamps.append(now_mono)

            if len(raw_text.encode("utf-8", errors="ignore")) > _WS_MAX_TEXT_FRAME_BYTES and '"audio_base64"' not in raw_text:
                await voice_ws_manager.send_to_user(
                    user.id, "voice_error", {"detail": "WebSocket text frame exceeds maximum allowed size."}
                )
                continue
            if raw_text.strip().lower() == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            try:
                msg = json.loads(raw_text)
            except json.JSONDecodeError:
                await voice_ws_manager.send_to_user(
                    user.id, "voice_error", {"detail": "Invalid JSON frame."}
                )
                continue
            if not isinstance(msg, dict):
                await voice_ws_manager.send_to_user(
                    user.id, "voice_error", {"detail": "WebSocket frame must be a JSON object."}
                )
                continue

            msg_type = msg.get("type", "")
            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
            elif msg_type == "reset_session":
                requested_sid = msg.get("session_uuid")
                session = create_or_resume_session(
                    db,
                    user_id=user.id,
                    session_uuid=str(requested_sid)[:64] if requested_sid else None,
                )
                active_session_uuid = session.session_uuid
                audio_buffer.clear()
                await voice_ws_manager.send_to_user(
                    user.id,
                    "voice_session_ready",
                    {
                        "session_uuid": active_session_uuid,
                        "operating_mode": session.operating_mode,
                        "preferred_language": session.preferred_language,
                        "wake_word": settings.VOICE_WAKE_PHRASE,
                        "audio_retained": False,
                        "reset": True,
                    },
                )
            elif msg_type == "text_utterance":
                try:
                    res = await transcribe_speech_pipeline(
                        db,
                        user_id=user.id,
                        session_uuid=str(msg.get("session_uuid") or active_session_uuid),
                        text_hint=str(msg.get("text", "")),
                        language_hint=msg.get("language_hint"),
                    )
                    await voice_ws_manager.send_to_user(user.id, "final_transcript", res)
                except (AudioValidationError, ValueError, PermissionError) as exc:
                    await voice_ws_manager.send_to_user(user.id, "voice_error", {"detail": str(exc)})
            elif msg_type == "chat_utterance":
                try:
                    raw_ws_text = msg.get("text")
                    if not msg.get("audio_base64") and (
                        not isinstance(raw_ws_text, str) or not raw_ws_text.strip()
                    ):
                        await voice_ws_manager.send_to_user(
                            user.id,
                            "voice_error",
                            {"detail": "No speech detected — say something or type a command below."},
                        )
                        continue
                    client_turn_id = str(msg.get("client_turn_id") or "").strip()[:64]
                    if client_turn_id:
                        now_idem = time.monotonic()
                        # Prune expired idempotency entries (>120s)
                        for k in [k for k, (ts, _) in _WS_VOICE_IDEMPOTENCY.items() if now_idem - ts > 120.0]:
                            _WS_VOICE_IDEMPOTENCY.pop(k, None)
                        cached_entry = _WS_VOICE_IDEMPOTENCY.get((user.id, client_turn_id))
                        if cached_entry is not None:
                            await voice_ws_manager.send_to_user(user.id, "voice_reply", cached_entry[1])
                            continue
                    target_session_uuid = active_session_uuid
                    if "session_uuid" in msg and msg.get("session_uuid") is None:
                        session = create_or_resume_session(db, user_id=user.id)
                        target_session_uuid = session.session_uuid
                    elif msg.get("session_uuid"):
                        target_session_uuid = str(msg["session_uuid"])[:64]
                    chat_res = await process_voice_chat_turn(
                        db,
                        user_id=user.id,
                        session_uuid=target_session_uuid,
                        text=msg.get("text"),
                        audio_base64=msg.get("audio_base64"),
                        audio_format=str(msg.get("audio_format", "wav")),
                        sample_rate=int(msg.get("sample_rate", 16000)),
                        channels=int(msg.get("channels", 1)),
                        language_hint=msg.get("language_hint"),
                        include_tts=bool(msg.get("include_tts", True)),
                    )
                    active_session_uuid = str(chat_res["session_uuid"])
                    chat_payload = {
                        **chat_res,
                        "created_at": chat_res["created_at"].isoformat(),
                    }
                    if client_turn_id:
                        _WS_VOICE_IDEMPOTENCY[(user.id, client_turn_id)] = (time.monotonic(), chat_payload)
                    await voice_ws_manager.send_to_user(user.id, "voice_reply", chat_payload)
                except (AudioValidationError, ValueError, PermissionError) as exc:
                    await voice_ws_manager.send_to_user(user.id, "voice_error", {"detail": str(exc)})
            elif msg_type == "audio_chunk":
                is_final = bool(msg.get("is_final", True))
                if not is_final:
                    partial_hint = str(msg.get("text_hint", "")).strip()
                    await voice_ws_manager.send_to_user(
                        user.id,
                        "partial_transcript",
                        {"text": partial_hint, "session_uuid": active_session_uuid},
                    )
                    continue
                try:
                    buf_bytes = bytes(audio_buffer) if audio_buffer and not msg.get("audio_base64") else None
                    audio_buffer.clear()
                    res = await transcribe_speech_pipeline(
                        db,
                        user_id=user.id,
                        session_uuid=active_session_uuid,
                        raw_bytes=buf_bytes,
                        audio_base64=msg.get("audio_base64"),
                        audio_format=str(msg.get("audio_format", "wav")),
                        sample_rate=int(msg.get("sample_rate", 16000)),
                        channels=int(msg.get("channels", 1)),
                        text_hint=msg.get("text_hint"),
                        language_hint=msg.get("language_hint"),
                    )
                    await voice_ws_manager.send_to_user(user.id, "final_transcript", res)
                except (AudioValidationError, ValueError, PermissionError) as exc:
                    audio_buffer.clear()
                    await voice_ws_manager.send_to_user(user.id, "voice_error", {"detail": str(exc)})
    except WebSocketDisconnect:
        pass
    finally:
        audio_buffer.clear()
        voice_ws_manager.disconnect(websocket)
