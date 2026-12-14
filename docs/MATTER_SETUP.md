# Matter Setup (`MatterAdapter`)

- **Status:** Implemented (`backend/app/hardware/adapters/bridges.py`); requires an external Matter Controller bridge (e.g. `python-matter-server` on LAN/gateway). Not tested against physical Matter hardware.
- **Features:** Commissioning workflow (`commission_node`), cluster-to-capability mapping (`0x0006` OnOff, `0x0008` Brightness, `0x0300` Color, `0x0101` Lock, `0x0201` Thermostat, `0x0402/0x0405/0x0406` sensors), command execution, health check.
