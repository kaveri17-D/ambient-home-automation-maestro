# Hardware Integration — ESP32 & Mosquitto MQTT

This directory contains the physical IoT firmware and wiring specifications for **Ambient Home Automation Maestro** as defined in `docs/Tech Stack.md` (`ESP32`, `MQTT`, `Mosquitto Broker`).

## MQTT Topic Contract

All hardware nodes communicate with the Mosquitto broker (`MQTT_BROKER_HOST:1883`) using the `ambient/` prefix:

| Direction | Topic | Payload Example |
|---|---|---|
| Backend → ESP32 | `ambient/devices/{hardware_id}/command` | `{"hardware_id":"esp32-living-light","is_on":true,"state_payload":{"brightness":85}}` |
| ESP32 → Backend | `ambient/devices/{hardware_id}/state` | `{"is_on":true,"state_payload":{"brightness":85}}` |
| ESP32 → Backend | `ambient/devices/{hardware_id}/status` | `online` (or `offline` via MQTT LWT) |
| ESP32 → Backend | `ambient/sensors/{hardware_id}/telemetry` | `{"value":24.3,"unit":"C"}` |

## Default ESP32 GPIO Pinout

- **GPIO 4:** DHT22 Temperature & Humidity Sensor
- **GPIO 34 (ADC1):** LDR Ambient Light Sensor
- **GPIO 27:** PIR Motion Sensor
- **GPIO 26:** Relay / LED PWM Output (`esp32-living-light`)

## Flashing

1. Open `hardware/esp32_maestro_node/esp32_maestro_node.ino` in Arduino IDE or PlatformIO.
2. Install libraries: `PubSubClient`, `ArduinoJson`, `DHT sensor library`.
3. Update `WIFI_SSID`, `WIFI_PASSWORD`, and `MQTT_BROKER_IP` with your local network credentials (never commit credentials).
4. Register the matching `hardware_id` in the Ambient Maestro Dashboard with protocol `mqtt`.
