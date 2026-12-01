# Architecture — Ambient Home Automation Maestro

## 1. System Topology

`Ambient Home Automation Maestro` implements the five-layer architecture specified in `docs/Architecture.md` and `docs/Tech Stack.md`:

```text
+-----------------------------------------------------------------------+
|                    Frontend (Next.js 15 + React 19)                   |
|  Dashboard | Rooms | Devices | Sensors | Automations | AI | Simulator |
|  Web Speech API (Voice) | Recharts | shadcn/ui | Framer Motion        |
+-----------------------------+--------------------+--------------------+
                              | REST (JWT/JSON)    | WebSocket (/ws/live)
                              v                    v
+-----------------------------------------------------------------------+
|                    Backend API (FastAPI + Uvicorn)                    |
|  Auth (JWT+bcrypt) | CRUD | Validation (Pydantic) | WS Broadcaster    |
+-------+-------------------------+------------------------+------------+
        |                         |                        |
        v                         v                        v
+-------------------+   +--------------------+   +----------------------+
| AI Agent Layer    |   | Automation Engine  |   | IoT Device Layer     |
| (LangGraph)       |   | Rule Evaluator     |   | MQTT Bridge          |
| - Supervisor      |   | Cooldown/Dedup     |   | (Mosquitto Broker)   |
| - Planner         |   | Conflict Guard     |   | + Modular Simulator  |
| - Device          |   | Override Respect   |   | + ESP32 Nodes        |
| - Weather         |   +---------+----------+   +----------+-----------+
| - Memory          |             |                         |
| - Notification    |             |                         |
| - Energy Opt.     |             |                         |
| - Safety Monitor  |             |                         |
+--------+----------+             |                         |
         |                        v                         v
+--------+--------------------------------------------------------------+
|                       Persistence & Event Bus                         |
|  PostgreSQL (SQLAlchemy + Alembic) | Redis (Cache/PubSub) | ChromaDB  |
+-----------------------------------------------------------------------+
```

## 2. Data & Control Flows

### 2.1 Sensor Telemetry & Automation Loop
1. **Ingress:** Physical ESP32 nodes publish JSON telemetry to `ambient/sensors/{hardware_id}/telemetry` on Mosquitto, or the modular `IoTSimulator` emits realistic sensor readings.
2. **Persistence & Cache:** Telemetry is validated and stored in `sensor_readings`, `sensors.current_value` is updated in PostgreSQL, and live snapshots are cached in Redis.
3. **Rule Evaluation:** The `AutomationEngine` evaluates enabled `automation_rules` matching the sensor/room/occupancy/safety context, enforces cooldowns, manual override windows, and action priority conflict resolution, executes validated device actions, and writes `automation_executions`.
4. **Live Broadcast:** All state changes (`sensor_reading`, `device_state`, `automation_executed`, `notification`) are fanned out over `/ws/live` to connected dashboard clients.

### 2.2 Multi-Agent Natural Language & Voice Pipeline
1. User enters a command via text or Web Speech API voice recognition (`POST /api/v1/ai/command`).
2. **Supervisor Agent** classifies intent and routes through the LangGraph state machine.
3. **Memory Agent** retrieves user preferences/recent context; **Weather Agent** supplies outdoor climate context; **Planner Agent** constructs an ordered action plan.
4. **Safety Monitoring Agent** & **Energy Optimization Agent** audit proposed actions (blocking unsafe actions or suggesting eco adjustments).
5. **Device Agent** validates target device IDs and state payloads before invoking the shared device control service.
6. **Notification Agent** emits user alerts when appropriate.
7. When `GEMINI_API_KEY` is omitted or unreachable, the graph seamlessly runs its deterministic intent/planner fallback so core smart-home commands remain functional.

## 3. Environment Variable Inventory

| Variable | Used By | Required? | Source | Development Default |
|---|---|---|---|---|
| `ENVIRONMENT` | Backend | Yes | `.env` | `development` |
| `DATABASE_URL` | Backend / Alembic | Yes | `.env` / Neon | `postgresql+psycopg://ambient:ambient_local_dev_password@localhost:5433/ambient_maestro` |
| `REDIS_URL` | Backend | Optional (degrades to in-memory) | `.env` / Upstash | `redis://localhost:6380/0` |
| `JWT_SECRET_KEY` | Backend Auth | Yes (enforced non-default in prod) | `.env` | Local generated secret in dev |
| `JWT_ALGORITHM` | Backend Auth | No | `.env` | `HS256` |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Backend Auth | No | `.env` | `1440` |
| `CORS_ORIGINS` | Backend | Yes | `.env` | `http://localhost:3000,http://127.0.0.1:3000` |
| `GEMINI_API_KEY` | AI Layer | Optional (fallback active if empty) | `.env` | `""` |
| `GEMINI_PRO_MODEL` | AI Layer | No | `.env` | `gemini-2.5-pro` |
| `GEMINI_FLASH_MODEL` | AI Layer | No | `.env` | `gemini-2.5-flash` |
| `ENABLE_CHROMADB` | Memory Agent | No | `.env` | `false` |
| `CHROMA_PERSIST_DIR` | Memory Agent | No | `.env` | `./chroma_data` |
| `OPENWEATHER_API_KEY` | Weather Agent | Optional (Open-Meteo default) | `.env` | `""` |
| `MQTT_ENABLED` | IoT Layer | No | `.env` | `true` |
| `MQTT_BROKER_HOST` | IoT Layer | No | `.env` | `localhost` |
| `MQTT_BROKER_PORT` | IoT Layer | No | `.env` | `1883` |
| `MQTT_USERNAME` / `MQTT_PASSWORD` | IoT Layer | Optional | `.env` | `""` |
| `SIMULATOR_ENABLED_ON_STARTUP` | IoT Simulator | No | `.env` | `true` |
| `SIMULATOR_TICK_SECONDS` | IoT Simulator | No | `.env` | `4.0` |
| `NEXT_PUBLIC_API_URL` | Frontend | Yes | `frontend/.env.local` | `http://localhost:8000` |
| `NEXT_PUBLIC_WS_URL` | Frontend | Yes | `frontend/.env.local` | `ws://localhost:8000/ws/live` |
