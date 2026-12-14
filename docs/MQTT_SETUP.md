# MQTT Setup (`MQTTProtocolAdapter`)

- **Status:** Implemented (`backend/app/hardware/adapters/mqtt.py`); tested with unit/validation tests. Physical broker + ESP32 validation pending physical hardware.
- **Capabilities:** MQTT v3.1.1 & v5, TLS (`tls_enabled`, `ca_certs`), username/password auth, configurable topic templates (`{prefix}/devices/{device_id}/command`), Birth/LWT (`status`), QoS 0/1/2, duplicate payload protection, command acknowledgement correlation (`ack` topic).
