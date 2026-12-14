# Stage 3 — Hardware, ESP32 Firmware & MQTT E2E Validation Report

- **Physical Hardware Availability:** `NO_USB_SERIAL_HARDWARE` (`/dev/ttyUSB*` / `/dev/ttyACM*` absent); `pio`/`arduino-cli` not installed. **0 physical boards tested.**
- **ESP32 Firmware (`firmware/esp32_ziva/`):** Hardened with `esp_task_wdt` (15s watchdog), optional `WiFiClientSecure` (`ZIVA_MQTT_TLS`), safe boot relay `LOW`, LWT/Birth, discovery, correlated acks, ArduinoOTA, and 5 device profiles (`smart_light.h`, `smart_plug.h`, `temp_humidity_sensor.h`, `motion_sensor.h`, `fan_controller.h`).
- **Live MQTT Broker E2E (`127.0.0.1:1883`, simulated ESP32 node):**
  - `MQTTProtocolAdapter.connect()` -> `True`
  - Discovery -> `['esp32-sim-e2e-01']`
  - Command + Ack -> `CommandResult(success=True, acknowledged=True, status='acknowledged', latency_ms=46)`, state `{'is_on': True}`
  - Offline LWT guard -> rejected command cleanly (`Device 'esp32-sim-e2e-01' is marked offline via MQTT availability.`)
- **Protocol Status:** Simulator (live Preview verified), MQTT (live broker + simulated node verified), Home Assistant/ESPHome/HTTP LAN/Gateway (unit/mocked integration tested), Matter/Zigbee/Z-Wave/BLE (adapter architecture implemented; physical controllers pending).
