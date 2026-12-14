# End-to-End Acceptance Report

- **Live Preview Browser E2E (previously verified on Preview):** Registration (`/register`), Rooms (`/rooms`), Devices (`/devices`), Hardware Integrations (`/integrations` + `/settings`), Ziva AI (`/ai`), Microphone `MediaRecorder` fallback → `GeminiAudioASRAdapter` → `control_device` → `/devices` ON state, **0 console errors**, **0 failed HTTP requests**.
- **Cross-Stage Automated E2E (`test_cross_stage_e2e.py`):** Voice command → Simulator device ON → Scheduled action due tick → Device OFF → Persistent memory round-trip → Gateway offline queue & flush (**Passed**).
- **Live MQTT Broker E2E (`127.0.0.1:1883`):** Simulated ESP32 node discovery, `turn_on` command + correlated ack (`46 ms`), and offline LWT guard (**Passed**).
