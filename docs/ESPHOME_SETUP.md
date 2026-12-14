# ESPHome Setup (`ESPHomeAdapter`)

- **Status:** Implemented (`backend/app/hardware/adapters/esphome.py`); protected by `is_authorized_local_host()` SSRF guard (allows RFC1918/`.local`, blocks `169.254.169.254` and arbitrary public IPs).
- **Supports:** ESP32/ESP8266 Web Server API entities (`light`, `switch`, `fan`, `sensor`, `binary_sensor`).
