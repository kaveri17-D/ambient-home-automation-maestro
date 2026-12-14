# Hardware Compatibility Matrix

| Protocol / Platform | Adapter | Status | Verification Evidence | Hardware / Gateway Requirement |
|---|---|---|---|---|
| Simulator (`simulator`) | Built-in | Implemented & Verified | Live Preview + Pytest | None |
| MQTT v3.1.1 / v5 | `MQTTProtocolAdapter` | Implemented | Unit & validation tests | Mosquitto / MQTT broker |
| Home Assistant | `HomeAssistantAdapter` | Implemented | Mocked REST E2E (`test_hardware_platform.py`) | Home Assistant + Token |
| ESPHome | `ESPHomeAdapter` | Implemented | SSRF & config tests | ESPHome node on LAN |
| Wi-Fi / LAN HTTP | `HTTPLanAdapter` | Implemented | SSRF & config tests | Local RFC1918/`.local` device |
| Matter | `MatterAdapter` | Implemented | Adapter contract | Matter Controller bridge |
| Zigbee | `ZigbeeAdapter` | Implemented | Adapter contract | Zigbee coordinator + Zigbee2MQTT |
| Z-Wave | `ZWaveAdapter` | Implemented | Adapter contract | Z-Wave stick + Z-Wave JS UI |
| Bluetooth LE | `BluetoothLEAdapter` | Implemented (Gateway-only) | Serverless rejection verified | Local Ziva IoT Gateway (`ble` blocked on Vercel) |
| Custom ESP32 SDK | `ExampleESP32CustomDriver` | Implemented | SDK registry tests | ESP32 `/ziva/info` & `/ziva/command` |
