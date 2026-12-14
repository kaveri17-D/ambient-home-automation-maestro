# Ziva — Remaining Physical Hardware & Native App Work (`ZIVA_REMAINING_HARDWARE_AND_APP_WORK.md`)

All core Ziva software subsystems are implemented and verified. Only two external product milestones remain:

## 1. Physical IoT Hardware Integration
- **ESP32 Actuator & Sensor Firmware (`hardware/`):** Flash Wi-Fi/MQTT firmware onto physical relay boards, dimmers, fan speed controllers, door locks, and DHT22/BH1750/MQ-2 sensors using the existing `ambient/devices/<hardware_id>/command` and `ambient/sensors/<hardware_id>/telemetry` MQTT contract.
- **Local MQTT Broker & Edge Host:** Run Mosquitto (`MQTT_ENABLED=true`) and the self-hosted Ziva FastAPI + Ollama + Piper/Whisper runtime on a dedicated local host (workstation/mini-PC/Raspberry Pi + GPU) for always-on wake word, local TTS/ASR, and 5 s background scheduling.
- **Voice Satellites:** Connect physical I2S microphones and speakers (ESP32-S3-BOX or USB mic/speaker) to `/ws/voice` for hands-free room audio.

## 2. Native Android / iOS Applications
- **Mobile Client:** Build React Native / Flutter / native Kotlin & Swift apps consuming existing `/api/v1/*` JWT endpoints, `/ws/live`, and `/ws/voice`.
- **Push Notifications & Background Audio:** Wire FCM (Android) and APNs (iOS) to `notification_service.py` for background delivery of due reminders, timers, alarms, and safety alerts.
- **On-Device Wake Word & Google Sign-In:** Register native Google OAuth client IDs once Google Cloud OAuth credentials are provisioned (`docs/GOOGLE_AUTHENTICATION_SETUP.md`).
