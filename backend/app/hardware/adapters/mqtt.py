"""Production-grade MQTT 3.1.1 / 5 protocol adapter with TLS, LWT, QoS, and custom topic templates."""

from __future__ import annotations

import asyncio
import hashlib
import json
import ssl
import time
import uuid
from collections import deque
from datetime import UTC, datetime
from typing import Any

import paho.mqtt.client as mqtt

from app.hardware.base import CommandResult, DiscoveredDevice, ProtocolAdapter
from app.hardware.capabilities import infer_capabilities


class MQTTProtocolAdapter(ProtocolAdapter):
    """Configurable MQTT v3.1.1 / v5 adapter supporting TLS, custom topic templates, and command acks."""

    protocol = "mqtt"

    def __init__(self, integration_id: int | None, config: dict[str, Any], secrets: dict[str, Any]) -> None:
        super().__init__(integration_id, config, secrets)
        self._client: mqtt.Client | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._discovered: dict[str, DiscoveredDevice] = {}
        self._states: dict[str, dict[str, Any]] = {}
        self._availability: dict[str, bool] = {}
        self._pending_acks: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._recent_msg_hashes: deque[tuple[str, float]] = deque(maxlen=512)

    async def validate_configuration(self) -> tuple[bool, list[str]]:
        errors: list[str] = []
        host = str(self.config.get("broker_host", "")).strip()
        if not host:
            errors.append("broker_host is required for MQTT integration.")
        port = self.config.get("broker_port", 1883)
        try:
            p = int(port)
            if not (1 <= p <= 65535):
                errors.append("broker_port must be between 1 and 65535.")
        except (TypeError, ValueError):
            errors.append("broker_port must be a valid integer.")
        qos = int(self.config.get("qos", 1))
        if qos not in {0, 1, 2}:
            errors.append("qos must be 0, 1, or 2.")
        return len(errors) == 0, errors

    def _build_client(self) -> mqtt.Client:
        ver = str(self.config.get("protocol_version", "5")).strip()
        proto = mqtt.MQTTv5 if ver == "5" else mqtt.MQTTv311
        client_id = str(
            self.config.get("client_id") or f"ziva-hw-{self.integration_id or 'local'}-{uuid.uuid4().hex[:6]}"
        )
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
            protocol=proto,
        )
        username = str(self.config.get("username", "")).strip()
        password = str(self.secrets.get("password") or self.secrets.get("mqtt_password") or "")
        if username:
            client.username_pw_set(username, password or None)

        if bool(self.config.get("tls_enabled", False)):
            ca_certs = str(self.config.get("ca_certs", "")).strip() or None
            client.tls_set(ca_certs=ca_certs, cert_reqs=ssl.CERT_REQUIRED if ca_certs else ssl.CERT_NONE)

        prefix = str(self.config.get("topic_prefix", "ambient")).strip("/") or "ambient"
        lwt_topic = str(self.config.get("lwt_topic") or f"{prefix}/gateway/status")
        client.will_set(lwt_topic, payload=json.dumps({"status": "offline"}), qos=1, retain=True)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        return client

    async def connect(self) -> bool:
        valid, errs = await self.validate_configuration()
        if not valid:
            self._last_error = "; ".join(errs)
            self._connected = False
            return False
        if not self.circuit_breaker.allow_request():
            self._last_error = "Circuit breaker is open due to repeated MQTT failures."
            return False

        self._loop = asyncio.get_running_loop()
        host = str(self.config["broker_host"]).strip()
        port = int(self.config.get("broker_port", 1883))
        try:
            client = self._build_client()
            client.connect(host, port, keepalive=int(self.config.get("keepalive", 60)))
            client.loop_start()
            self._client = client
            self._connected = True
            self._last_error = None
            self.circuit_breaker.record_success()
            return True
        except Exception as exc:
            self._connected = False
            self._last_error = f"MQTT connection failed: {exc}"
            self.circuit_breaker.record_failure()
            return False

    async def disconnect(self) -> None:
        if self._client is not None:
            try:
                prefix = str(self.config.get("topic_prefix", "ambient")).strip("/") or "ambient"
                lwt_topic = str(self.config.get("lwt_topic") or f"{prefix}/gateway/status")
                self._client.publish(lwt_topic, json.dumps({"status": "offline"}), qos=1, retain=True)
                self._client.loop_stop()
                self._client.disconnect()
            except Exception:
                pass
            self._client = None
        self._connected = False

    def _on_connect(self, client: mqtt.Client, userdata: Any, flags: Any, reason_code: Any, properties: Any) -> None:
        if reason_code == 0 or getattr(reason_code, "value", 1) == 0:
            self._connected = True
            prefix = str(self.config.get("topic_prefix", "ambient")).strip("/") or "ambient"
            qos = int(self.config.get("qos", 1))
            client.publish(f"{prefix}/gateway/status", json.dumps({"status": "online"}), qos=qos, retain=True)
            for sub in (
                f"{prefix}/devices/+/state",
                f"{prefix}/devices/+/status",
                f"{prefix}/devices/+/ack",
                f"{prefix}/discovery/#",
                str(self.config.get("custom_subscribe_topic", "")).strip(),
            ):
                if sub:
                    client.subscribe(sub, qos=qos)
        else:
            self._connected = False
            self._last_error = f"MQTT connect rejected ({reason_code})"

    def _on_disconnect(self, *args: Any) -> None:
        self._connected = False

    def _is_duplicate(self, topic: str, raw_payload: bytes) -> bool:
        now = time.monotonic()
        digest = hashlib.sha256(topic.encode("utf-8") + b":" + raw_payload).hexdigest()
        for prev_digest, ts in self._recent_msg_hashes:
            if prev_digest == digest and (now - ts) < 1.5:
                return True
        self._recent_msg_hashes.append((digest, now))
        return False

    def _on_message(self, client: mqtt.Client, userdata: Any, msg: mqtt.MQTTMessage) -> None:
        if self._is_duplicate(msg.topic, msg.payload):
            return
        try:
            text = msg.payload.decode("utf-8", errors="replace")
            payload = json.loads(text) if text.strip().startswith("{") else {"raw": text}
        except Exception:
            payload = {"raw": msg.payload.decode("utf-8", errors="replace")}

        parts = msg.topic.split("/")
        if len(parts) >= 4 and parts[1] == "devices":
            native_id, channel = parts[2], parts[3]
            if channel == "ack":
                cmd_id = str(payload.get("command_id", ""))
                fut = self._pending_acks.get(cmd_id)
                if fut and not fut.done() and self._loop:
                    self._loop.call_soon_threadsafe(fut.set_result, payload)
            elif channel == "status":
                online = str(payload.get("status", payload.get("raw", ""))).lower() in {"online", "1", "true"}
                self._availability[native_id] = online
            elif channel == "state":
                self._states[native_id] = payload
        elif "discovery" in parts and len(parts) >= 3:
            native_id = str(payload.get("hardware_id") or payload.get("id") or parts[-1])
            dtype = str(payload.get("device_type", "generic"))
            self._discovered[native_id] = DiscoveredDevice(
                native_device_id=native_id,
                name=str(payload.get("name", native_id)),
                device_type=dtype,
                protocol="mqtt",
                manufacturer=str(payload.get("manufacturer", "MQTT")),
                model=str(payload.get("model", "Custom")),
                firmware_version=str(payload.get("firmware_version", "1.0.0")),
                capabilities=infer_capabilities(dtype, payload.get("capabilities")),
                current_state=dict(self._states.get(native_id, {})),
                is_online=self._availability.get(native_id, True),
            )

        if self._loop and self._event_callbacks:
            asyncio.run_coroutine_threadsafe(
                self.emit_event({"protocol": "mqtt", "topic": msg.topic, "payload": payload}),
                self._loop,
            )

    async def discover_devices(self) -> list[DiscoveredDevice]:
        if not self._connected:
            await self.connect()
        return list(self._discovered.values())

    async def get_device(self, native_device_id: str) -> DiscoveredDevice | None:
        return self._discovered.get(native_device_id)

    async def get_state(self, native_device_id: str) -> dict[str, Any]:
        return dict(self._states.get(native_device_id, {}))

    def render_command_topic(self, native_device_id: str) -> str:
        prefix = str(self.config.get("topic_prefix", "ambient")).strip("/") or "ambient"
        template = str(self.config.get("command_topic_template") or f"{prefix}/devices/{{device_id}}/command")
        return template.format(device_id=native_device_id, prefix=prefix)

    async def execute_command(
        self,
        native_device_id: str,
        action: str,
        params: dict[str, Any] | None = None,
    ) -> CommandResult:
        started = time.monotonic()
        if not self._connected or self._client is None:
            return CommandResult(
                success=False,
                acknowledged=False,
                status="failed",
                error="MQTT broker is not connected.",
            )
        if self._availability.get(native_device_id) is False:
            return CommandResult(
                success=False,
                acknowledged=False,
                status="failed",
                error=f"Device '{native_device_id}' is marked offline via MQTT availability.",
            )

        command_id = uuid.uuid4().hex
        topic = self.render_command_topic(native_device_id)
        qos = int(self.config.get("qos", 1))
        require_ack = bool(self.config.get("require_ack", True))
        ack_timeout = float(self.config.get("ack_timeout_seconds", 4.0))

        payload = {
            "command_id": command_id,
            "action": action,
            "params": params or {},
            "timestamp": datetime.now(UTC).isoformat(),
        }

        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] | None = None
        if require_ack:
            fut = loop.create_future()
            self._pending_acks[command_id] = fut

        try:
            info = self._client.publish(topic, json.dumps(payload), qos=qos, retain=False)
            info.wait_for_publish(timeout=3.0)
            if not require_ack:
                self.circuit_breaker.record_success()
                return CommandResult(
                    success=True,
                    acknowledged=False,
                    status="dispatched_unconfirmed",
                    new_state=dict(params or {}),
                    latency_ms=int((time.monotonic() - started) * 1000),
                )
            ack_payload = await asyncio.wait_for(fut, timeout=ack_timeout)  # type: ignore[arg-type]
            self.circuit_breaker.record_success()
            ack_ok = bool(ack_payload.get("ok", True))
            return CommandResult(
                success=ack_ok,
                acknowledged=True,
                status="acknowledged" if ack_ok else "failed",
                new_state=dict(ack_payload.get("state") or params or {}),
                error=None if ack_ok else str(ack_payload.get("error", "Device rejected command")),
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        except TimeoutError:
            self.circuit_breaker.record_failure()
            return CommandResult(
                success=False,
                acknowledged=False,
                status="timeout",
                error=f"Timed out waiting for MQTT device acknowledgement on '{native_device_id}'.",
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as exc:
            self.circuit_breaker.record_failure()
            return CommandResult(
                success=False,
                acknowledged=False,
                status="failed",
                error=f"MQTT publish failed: {exc}",
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        finally:
            self._pending_acks.pop(command_id, None)
