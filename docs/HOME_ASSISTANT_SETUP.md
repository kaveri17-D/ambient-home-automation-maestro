# Home Assistant Setup (`HomeAssistantAdapter`)

- **Status:** Implemented (`backend/app/hardware/adapters/home_assistant.py`); verified via mocked REST integration tests (`test_hardware_platform.py`).
- **Configuration:** Supply Home Assistant `base_url` and a Long-Lived Access Token (`access_token`, stored Fernet-encrypted and never returned to frontend). Maps `light`, `switch`, `fan`, `climate`, `lock`, `cover`, `camera`, `media_player`, `scene`, `sensor`, and `binary_sensor` entities.
