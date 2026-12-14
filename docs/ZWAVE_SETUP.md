# Z-Wave Setup (`ZWaveAdapter`)

- **Status:** Implemented (`backend/app/hardware/adapters/bridges.py`); requires a Z-Wave USB stick + Z-Wave JS UI bridge URL. Not tested against physical Z-Wave hardware.
- **Features:** Node discovery (`/nodes`), availability check (`status != dead`), capability mapping, command execution.
