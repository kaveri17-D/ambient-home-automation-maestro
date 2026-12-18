"""Mosquitto MQTT bridge for ESP32 and physical IoT hardware nodes."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import paho.mqtt.client as mqtt
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.ws_manager import ws_manager
from app.models import Device, Room, Sensor
from app.services.sensor_service import ingest_sensor_reading

logger = logging.getLogger("ambient.mqtt")


class MQTTBridge:
    """Manages persistent Mosquitto MQTT connection and bidirectional device/sensor messaging."""

    def __init__(self) -> None:
        self._client: mqtt.Client | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._connected: bool = False
        self._seen_msgs: dict[str, float] = {}

    @property
    def is_connected(self) -> bool:
        return self._connected

    async def start(self) -> None:
        settings = get_settings()
        if not settings.MQTT_ENABLED:
            logger.info("MQTT bridge disabled via MQTT_ENABLED=false.")
            return

        self._loop = asyncio.get_running_loop()
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"ambient-maestro-backend-{int(datetime.now(UTC).timestamp())}",
        )
        if settings.MQTT_USERNAME:
            client.username_pw_set(settings.MQTT_USERNAME, settings.MQTT_PASSWORD or None)
        if settings.MQTT_BROKER_PORT == 8883 or getattr(settings, "MQTT_USE_TLS", False):
            client.tls_set()
        client.reconnect_delay_set(min_delay=1, max_delay=60)
        client.will_set(f"{settings.MQTT_TOPIC_PREFIX}/backend/status", "offline", qos=1, retain=True)

        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message

        try:
            client.connect_async(settings.MQTT_BROKER_HOST, settings.MQTT_BROKER_PORT, keepalive=60)
            client.loop_start()
            self._client = client
            logger.info(
                "MQTT bridge connecting to %s:%d",
                settings.MQTT_BROKER_HOST,
                settings.MQTT_BROKER_PORT,
            )
        except Exception as exc:
            self._connected = False
            logger.warning("MQTT connection error (%s); continuing without broker.", exc)

    async def stop(self) -> None:
        if self._client is not None:
            try:
                self._client.loop_stop()
                self._client.disconnect()
            except Exception:
                pass
            self._client = None
        self._connected = False

    def _on_connect(self, client: mqtt.Client, userdata: Any, flags: Any, reason_code: Any, properties: Any) -> None:
        settings = get_settings()
        prefix = settings.MQTT_TOPIC_PREFIX
        if reason_code == 0:
            self._connected = True
            client.subscribe(f"{prefix}/sensors/+/telemetry", qos=1)
            client.subscribe(f"{prefix}/devices/+/state", qos=1)
            client.subscribe(f"{prefix}/devices/+/status", qos=1)
            client.publish(f"{prefix}/backend/status", "online", qos=1, retain=True)
            logger.info("MQTT connected and subscribed to %s/#", prefix)
        else:
            self._connected = False
            logger.warning("MQTT connect failed with reason code: %s", reason_code)

    def _on_disconnect(
        self, client: mqtt.Client, userdata: Any, disconnect_flags: Any, reason_code: Any, properties: Any
    ) -> None:
        self._connected = False
        logger.warning("MQTT disconnected (reason=%s)", reason_code)

    def _on_message(self, client: mqtt.Client, userdata: Any, msg: mqtt.MQTTMessage) -> None:
        if self._loop is None:
            return
        try:
            payload_str = msg.payload.decode("utf-8")
            asyncio.run_coroutine_threadsafe(
                self._handle_message(msg.topic, payload_str),
                self._loop,
            )
        except Exception as exc:
            logger.debug("Failed to schedule MQTT message %s: %s", msg.topic, exc)

    async def _handle_message(self, topic: str, payload_str: str) -> None:
        now = time.monotonic()
        dedup_key = f"{topic}:{payload_str}"
        for k in [k for k, ts in self._seen_msgs.items() if now - ts > 2.0]:
            self._seen_msgs.pop(k, None)
        if dedup_key in self._seen_msgs:
            return
        self._seen_msgs[dedup_key] = now

        parts = topic.split("/")
        if len(parts) < 4:
            return
        category, hardware_id, channel = parts[1], parts[2], parts[3]

        with SessionLocal() as db:
            if category == "sensors" and channel == "telemetry":
                try:
                    data = json.loads(payload_str)
                    value = float(data["value"])
                except Exception:
                    return
                sensor = db.scalar(select(Sensor).where(Sensor.hardware_id == hardware_id))
                if sensor is not None:
                    await ingest_sensor_reading(
                        db,
                        sensor,
                        value=value,
                        raw_payload=data,
                        source="mqtt",
                        mqtt_publisher=self,
                    )
            elif category == "devices" and channel == "status":
                device = db.scalar(select(Device).where(Device.hardware_id == hardware_id))
                if device is not None:
                    online = payload_str.strip().lower() in {"online", "1", "true"}
                    device.is_online = online
                    device.last_seen_at = datetime.now(UTC)
                    db.commit()
                    room = db.get(Room, device.room_id)
                    if room is not None:
                        await ws_manager.broadcast(
                            "device_state",
                            {
                                "id": device.id,
                                "room_id": device.room_id,
                                "name": device.name,
                                "is_online": device.is_online,
                                "is_on": device.is_on,
                                "state_payload": device.state_payload,
                                "power_watts": device.power_watts,
                                "source": "mqtt",
                            },
                            user_id=room.user_id,
                        )
            elif category == "devices" and channel == "state":
                try:
                    data = json.loads(payload_str)
                except Exception:
                    return
                device = db.scalar(select(Device).where(Device.hardware_id == hardware_id))
                if device is not None:
                    if "is_on" in data:
                        device.is_on = bool(data["is_on"])
                    if isinstance(data.get("state_payload"), dict):
                        device.state_payload = {**(device.state_payload or {}), **data["state_payload"]}
                    device.is_online = True
                    device.last_seen_at = datetime.now(UTC)
                    db.commit()

    async def publish_device_command(self, device: Device) -> bool:
        if self._client is None or not self._connected:
            return False
        settings = get_settings()
        topic = device.mqtt_topic or f"{settings.MQTT_TOPIC_PREFIX}/devices/{device.hardware_id}/command"
        payload = json.dumps(
            {
                "command_id": uuid.uuid4().hex[:12],
                "hardware_id": device.hardware_id,
                "is_on": device.is_on,
                "state_payload": device.state_payload or {},
                "timestamp": datetime.now(UTC).isoformat(),
            }
        )
        info = self._client.publish(topic, payload, qos=1)
        return bool(info.rc == mqtt.MQTT_ERR_SUCCESS)


mqtt_bridge = MQTTBridge()
