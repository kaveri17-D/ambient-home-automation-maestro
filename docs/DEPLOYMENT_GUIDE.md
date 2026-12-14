# Deployment Guide

1. **Cloud Control Plane (Vercel Preview + Neon PostgreSQL):**
   - Run Alembic migrations (`alembic upgrade head`) against `DATABASE_URL` (head: `a1b2c3d4e5f6`).
   - Deploy via `vercel deploy --yes` (Preview) and bind `ambient-home-automation-maestro-git-main-kaveri-d.vercel.app`.
2. **Persistent IoT Gateway (`gateway/ziva_gateway.py`):**
   - Run on local Linux/Raspberry Pi host with `ZIVA_CLOUD_URL` and `ZIVA_GATEWAY_TOKEN` to bridge local MQTT, Matter, Zigbee, Z-Wave, ESPHome, LAN HTTP, and BLE devices.
