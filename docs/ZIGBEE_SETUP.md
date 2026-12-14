# Zigbee Setup (`ZigbeeAdapter`)

- **Status:** Implemented (`backend/app/hardware/adapters/bridges.py`); requires a Zigbee coordinator + Zigbee2MQTT bridge URL. Not tested against physical Zigbee hardware.
- **Features:** Coordinator health check, `permit_join` pairing, `/bridge/devices` discovery & capability inference, `/devices/{id}/set` command dispatch.
