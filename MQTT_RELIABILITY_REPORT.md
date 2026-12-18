# MQTT Reliability Report

## 1. Implementation ([mqtt_bridge.py](file:///home/system/Desktop/AMBIENT/backend/app/iot/mqtt_bridge.py))
- Persistent `paho-mqtt` v2 client with `reconnect_delay_set(min_delay=1, max_delay=60)` exponential backoff.
- Last Will and Testament (`ambient/backend/status` = `"offline"`, QoS `1`, `retain=True`) and `"online"` birth message in `_on_connect`.
- Automatic TLS (`client.tls_set()`) when `MQTT_BROKER_PORT == 8883` or `MQTT_USE_TLS=True`.
- QoS `1` subscription restoration for `sensors/+/telemetry`, `devices/+/state`, `devices/+/status`.
- Bounded `2s` duplicate message deduplication (`_seen_msgs`), `command_id` correlation in `publish_device_command`, and boolean `MQTT_ERR_SUCCESS` verification (never claims publish success when disconnected).

## 2. Verification
- `test_mqtt_bridge_dedup_invalid_payload_and_disconnected_publish` **PASSED** (verified disconnected `publish_device_command` returns `False`, malformed topics/JSON are rejected safely, and duplicate QoS deliveries are deduplicated).
- Local Mosquitto (`localhost:1883`) connected and subscribed cleanly in `test_core_reliability_p0_p1.py`.

## 3. Managed Cloud MQTT (Preview Blocker)
- Vercel Preview `/health` reports `mqtt: "disconnected"` because no public TLS broker (`MQTT_BROKER_HOST`, `MQTT_BROKER_PORT=8883`, `MQTT_USERNAME`, `MQTT_PASSWORD`) is configured in Preview.
- **Economical Option:** HiveMQ Cloud Serverless (free up to 10 GB/month & 100 connections) — configure `MQTT_ENABLED=true`, `MQTT_BROKER_HOST`, `MQTT_BROKER_PORT=8883`, `MQTT_USERNAME`, `MQTT_PASSWORD` in Vercel **Preview** only.
