"""FastAPI application entrypoint for Ambient Home Automation Maestro."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.database import check_database_health, get_db
from app.core.logging import setup_logging
from app.core.redis_client import redis_manager
from app.core.security import decode_access_token
from app.core.ws_manager import ws_manager
from app.iot.mqtt_bridge import mqtt_bridge
from app.iot.simulator import iot_simulator
from app.models import User

setup_logging()
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_startup()
    await redis_manager.connect()
    await mqtt_bridge.start()
    await iot_simulator.start()
    try:
        yield
    finally:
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

app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/health", tags=["System"])
async def health_check() -> dict[str, Any]:
    db_ok = check_database_health()
    redis_ok = await redis_manager.ping()
    return {
        "status": "ok" if db_ok else "degraded",
        "environment": settings.ENVIRONMENT,
        "services": {
            "database": "connected" if db_ok else "disconnected",
            "redis": "connected" if redis_ok else "fallback_memory",
            "mqtt": "connected" if mqtt_bridge.is_connected else "disconnected",
            "simulator": "running" if iot_simulator.is_enabled else "stopped",
            "ai_gemini": "configured" if settings.gemini_configured else "fallback_deterministic",
        },
        "websocket_clients": ws_manager.active_count,
    }


@app.websocket("/ws/live")
async def live_websocket(
    websocket: WebSocket,
    token: str | None = None,
    db: Session = Depends(get_db),
) -> None:
    if not token:
        await websocket.close(code=1008)
        return
    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except Exception:
        await websocket.close(code=1008)
        return

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        await websocket.close(code=1008)
        return

    await ws_manager.connect(websocket, user_id=user.id)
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
