# ESP32 / ESP8266 Firmware Starter Guide

Location: `firmware/esp32_ziva/`
- **Build (`PlatformIO`):** `pio run -e esp32dev` (ESP32) or `pio run -e nodemcuv2` (ESP8266).
- **Safety:** Relays initialize `LOW` (`ZIVA_RELAY_DEFAULT_STATE`) on boot.
- **Profiles (`firmware/esp32_ziva/examples/`):** `smart_light.h`, `smart_plug.h`, `temp_humidity_sensor.h`, `motion_sensor.h`, `fan_controller.h`.
- **Protocol:** Connects to Wi-Fi + MQTT, publishes LWT `offline`/Birth `online`, announces discovery on `ambient/discovery/<id>`, executes commands on `ambient/devices/<id>/command`, and publishes JSON acks on `ambient/devices/<id>/ack`.
- **Verification Note:** Firmware source is complete; flashing and physical hardware testing require physical ESP32/ESP8266 boards.
