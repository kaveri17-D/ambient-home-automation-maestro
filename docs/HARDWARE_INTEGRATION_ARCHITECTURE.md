# Hardware Integration Architecture

Implemented in `backend/app/hardware/`:
- **Manager (`manager.py`):** Integration registry, isolated per-integration adapter lifecycle, circuit breakers (`CircuitBreaker`), exponential backoff retries (`retry_with_backoff`), discovery engine, and acknowledged command pipeline (`DeviceCommand`).
- **Base Contract (`base.py`):** `ProtocolAdapter` ABC defining `validate_configuration`, `connect`, `disconnect`, `discover_devices`, `get_device`, `get_state`, `execute_command`, `subscribe_events`, `unsubscribe_events`, `get_health`.
- **Secrets (`secrets.py`):** Fernet symmetric encryption (`HARDWARE_ENCRYPTION_KEY` or key derived from `JWT_SECRET_KEY`) and `redact_config()` so credentials are never returned to the frontend.
