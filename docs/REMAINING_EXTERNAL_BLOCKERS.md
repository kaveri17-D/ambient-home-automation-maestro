# Remaining External Blockers

1. **Physical IoT Hardware & Flashing Toolchain:** No ESP32/ESP8266 boards (`/dev/ttyUSB*`/`/dev/ttyACM*`), Matter controller, Zigbee2MQTT coordinator, Z-Wave stick, or `pio`/`arduino-cli` toolchain attached to this host.
2. **Google OAuth Credentials:** `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` are not provisioned (Google Cloud `accounts.google.com` blocked by host browser policy).
3. **Production Managed Redis & MQTT:** Local Redis (`localhost:6380`) and MQTT (`127.0.0.1:1883`) are operational locally; cloud Preview uses in-memory Redis fallback (`REDIS_URL` not attached in Vercel Preview).
4. **Semver-Major Frontend Transitive Vulnerabilities:** `npm audit --omit=dev` reports `2` high (`postcss` via `next`, `zod`) and `1` moderate (`next`) requiring breaking upgrades (`next@16.5.1`, `zod@4.6.7`).
5. **Production Deployment Hold:** Production (`ambient-home-automation-maestro.vercel.app`) remains untouched pending explicit user authorization.
