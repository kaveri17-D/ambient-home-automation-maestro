# Ziva Production Architecture

## 1. Three-Plane Split Architecture
- **Cloud Control Plane (Vercel + Neon PostgreSQL):** Next.js 15 Control Center, FastAPI REST APIs, JWT/OIDC auth, Fernet-encrypted integration configs, AI orchestration (`GeminiProvider`, optional `OllamaProvider`), Neon PostgreSQL (`a1b2c3d4e5f6`).
- **Persistent IoT Gateway (`gateway/ziva_gateway.py`):** Long-lived local service on LAN/Raspberry Pi/workstation bridging MQTT, Matter, Zigbee2MQTT, Z-Wave JS, BLE, and LAN/ESPHome devices with offline telemetry queuing and state reconciliation.
- **Edge Devices (`firmware/esp32_ziva/`):** ESP32/ESP8266 nodes communicating over MQTT v3.1.1/v5 or ESPHome APIs with LWT availability and command acknowledgements.

## 2. Observability & Health
- Correlation IDs (`X-Correlation-ID` middleware + `app.core.logging`)
- `/health` (DB, Redis, MQTT, AI, ASR, WebSocket counts)
- `/ready` (DB readiness)
- `/metrics` (active adapters, WS clients, simulator/MQTT state)
