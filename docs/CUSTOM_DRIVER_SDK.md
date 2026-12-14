# Custom Driver SDK (`backend/app/hardware/sdk/`)

- **Contract:** Subclass `ProtocolAdapter` (`backend/app/hardware/base.py`) and register a `DriverManifest` (`min_core_version="1.0"`) via `custom_driver_registry.register(manifest, AdapterClass)`.
- **Reference Implementation:** `backend/app/hardware/sdk/example_esp32_driver.py` (`ExampleESP32CustomDriver`, `driver_id="ziva_esp32_custom_v1"`).
- **Discovery:** Registered drivers automatically appear in `GET /api/v1/hardware/catalog` without modifying the core command engine.
