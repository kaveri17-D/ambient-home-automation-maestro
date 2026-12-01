# Implementation Plan — Ambient Home Automation Maestro

## 1. Recovered Original Architecture

Per `docs/Architecture.md`, `docs/Problem Statement.md`, `docs/Requirements.md`, and `README.md`, the system follows a five-tier modular architecture communicating via **REST APIs**, **WebSockets**, and **MQTT**:

```text
Frontend (Next.js 15 / React 19 / Tailwind / shadcn/ui / Web Speech API)
   │  REST (HTTPS/JSON + JWT) & WebSockets (real-time telemetry, device state, agent events)
   ▼
Backend API (FastAPI / Python / Pydantic / Uvicorn)
   ├── Auth & Security (JWT + bcrypt)
   ├── Ambient Automation Engine (Rule evaluator, scheduler, conflict & deduplication guard)
   ├── AI Agent Layer (LangGraph + LangChain + Gemini 2.5 Pro / Flash)
   │     ├── Supervisor Agent
   │     ├── Planner Agent
   │     ├── Device Agent
   │     ├── Weather Agent
   │     ├── Memory Agent (PostgreSQL + optional ChromaDB)
   │     ├── Notification Agent
   │     ├── Energy Optimization Agent
   │     └── Safety Monitoring Agent
   └── IoT Device Layer (MQTT / Mosquitto client + Modular IoT Simulator)
         ├── Physical Hardware (ESP32 nodes via MQTT topics)
         └── Simulated Devices & Sensors (toggleable runtime generator)
   │
   ▼
Database & State Layer
   ├── PostgreSQL (SQLAlchemy + Alembic) — persistent domain state & telemetry history
   ├── Redis — pub/sub event bus, rate/dedup state, live telemetry cache
   └── ChromaDB (Optional) — semantic memory & user preference embeddings
```

---

## 2. Verified Technology Stack (from `docs/Tech Stack.md`)

| Layer | Technologies | Notes / Assumptions |
|---|---|---|
| **Frontend** | Next.js 15, React 19, TypeScript, Tailwind CSS, shadcn/ui, Framer Motion, React Hook Form, Zod, Recharts | App Router; Web Speech API for voice commands with text command fallback |
| **Backend** | FastAPI, Python (3.11 venv), SQLAlchemy 2.x, Alembic, Pydantic v2, Uvicorn | Async FastAPI with lifespan workers for MQTT, Simulator, and Automation Engine |
| **AI Layer** | Gemini 2.5 Pro, Gemini 2.5 Flash, LangGraph, LangChain (`langchain-google-genai`) | Optional `GEMINI_API_KEY`; deterministic rule/intent fallback when key absent |
| **AI Agents** | Supervisor, Planner, Device, Weather, Memory, Notification, Energy Optimization, Safety Monitoring | Coordinated via a stateful LangGraph `StateGraph` |
| **Database** | PostgreSQL, Redis, ChromaDB (Optional) | SQLite fallback ONLY if explicitly configured in tests; default dev uses PostgreSQL + Redis |
| **Auth** | JWT (`PyJWT` / `python-jose`), `bcrypt` | Access token + role-based user ownership checks |
| **IoT** | ESP32, MQTT, Mosquitto Broker (`aiomqtt` / `paho-mqtt`) | Graceful degradation to in-memory/Redis event bus if Mosquitto broker unreachable |
| **Deployment** | Frontend → Vercel, Backend → Railway, DB → Neon PostgreSQL, Redis → Upstash, MQTT → Railway / Raspberry Pi | Local full stack via `docker-compose.yml` |

*Assumptions labeled clearly:*
- *Weather Agent* uses Open-Meteo HTTP API (keyless) with optional `OPENWEATHER_API_KEY` and offline weather fallback.
- *Voice Commands* use browser Web Speech API (`SpeechRecognition`) plus backend `/api/v1/ai/command` natural-language pipeline so voice and text commands share validated execution.

---

## 3. Current Project Structure

```text
/home/system/Desktop/AMBIENT
├── .gitignore                 (0 bytes)
├── LICENSE                    (0 bytes)
├── README.md                  (original overview & planned folder structure)
├── progress.md                (Day 1 log)
├── RECOVERY_REPORT.md         (Phase 0 deliverable)
├── IMPLEMENTATION_PLAN.md     (Phase 1 deliverable)
└── docs/
    ├── Architecture.md
    ├── Meeting Notes.md
    ├── Problem Statement.md
    ├── Requirements.md
    └── Tech Stack.md
```

---

## 4. Proposed Final Project Structure

```text
AMBIENT/
├── .gitignore
├── .env.example
├── LICENSE
├── README.md
├── RECOVERY_REPORT.md
├── IMPLEMENTATION_PLAN.md
├── ARCHITECTURE.md
├── DEPLOYMENT.md
├── progress.md
├── docker-compose.yml
├── docs/                              # Preserved original documentation
├── backend/
│   ├── .env.example
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/
│   ├── app/
│   │   ├── main.py                    # FastAPI app, lifespan, CORS, routers, WS
│   │   ├── core/
│   │   │   ├── config.py              # Pydantic Settings & startup env validation
│   │   │   ├── database.py            # SQLAlchemy engine & session dependency
│   │   │   ├── redis_client.py        # Async Redis client with safe fallback
│   │   │   ├── security.py            # bcrypt hashing & JWT creation/verification
│   │   │   └── logging.py             # Structured logging
│   │   ├── models/                    # SQLAlchemy ORM models
│   │   ├── schemas/                   # Pydantic v2 request/response schemas
│   │   ├── api/v1/                    # Auth, Rooms, Devices, Sensors, Rules, AI, Simulator, Notifications, Energy, Safety, WS
│   │   ├── services/                  # Auth, Device, Automation Engine, Energy, Safety, Notification services
│   │   ├── agents/                    # LangGraph multi-agent system (all 8 agents + fallback)
│   │   └── iot/                       # MQTT Mosquitto manager + modular IoT Simulator
│   ├── scripts/
│   │   └── seed.py                    # Idempotent initial demo user, rooms, devices, rules
│   └── tests/                         # Pytest API, automation, agent, and simulator tests
├── frontend/
│   ├── .env.example
│   ├── Dockerfile
│   ├── package.json
│   ├── next.config.ts
│   ├── tailwind.config.ts
│   ├── components.json
│   └── src/
│       ├── app/                       # Next.js 15 App Router pages (login, register, dashboard, rooms, devices, sensors, automations, ai, energy, safety, simulator, settings)
│       ├── components/                # shadcn/ui primitives + domain components (layout, charts, device cards, rule builder, voice/AI console)
│       ├── lib/                       # API client, Zod schemas, WebSocket hook, auth context
│       └── types/                     # Shared TypeScript interfaces matching backend schemas
├── hardware/
│   ├── README.md                      # ESP32 wiring, pinout, MQTT topic contract
│   └── esp32_maestro_node/
│       └── esp32_maestro_node.ino     # Production-structured ESP32 MQTT firmware
└── deployment/
    ├── mosquitto/
    │   └── mosquitto.conf             # Mosquitto broker config (1883 MQTT + 9001 WS)
    ├── vercel.json                    # Vercel frontend deployment configuration
    └── railway.toml                   # Railway backend service configuration
```

---

## 5. Missing Components & Reconstruction Scope

1. **Environment & Git Security:** `.gitignore`, `.env.example`, `backend/.env.example`, `frontend/.env.example`, startup environment validator.
2. **Database & Migrations:** PostgreSQL schema (10 core tables), Alembic migrations, seed script.
3. **Backend API & Auth:** JWT + bcrypt auth, CRUD & control APIs, WebSocket `/ws/live` broadcaster, structured error handling.
4. **IoT Layer & Simulator:** MQTT Mosquitto bridge (`ambient/devices/<id>/...`, `ambient/sensors/<id>/...`), live realistic IoT simulator with UI/API controls (start/stop, sensor overrides, manual event trigger, disconnect/reconnect).
5. **Ambient Automation Engine:** Rule evaluation loop triggered by sensor readings, device state changes, occupancy, and time schedules; cooldown/deduplication, conflict resolution, manual override awareness, and execution history logs.
6. **Multi-Agent AI System:** LangGraph state machine connecting Supervisor, Planner, Device, Weather, Memory (ChromaDB optional), Notification, Energy Optimization, and Safety Monitoring agents using Gemini 2.5 Pro/Flash, plus validated tool calls and full non-AI deterministic fallback.
7. **Frontend Application:** Next.js 15 App Router UI with responsive sidebar/topbar, real-time WebSocket updates, interactive charts (Recharts), Framer Motion transitions, React Hook Form + Zod forms, Voice Assistant (Web Speech API), and Simulator Control Drawer/Page.
8. **Deployment & Verification:** `docker-compose.yml`, Dockerfiles, `ARCHITECTURE.md`, `DEPLOYMENT.md`, backend pytest suite, Next.js production build/lint/typecheck, and live browser E2E verification.

---

## 6. Database Schema Requirements (PostgreSQL + SQLAlchemy + Alembic)

1. `users`: `id`, `email` (unique, indexed), `full_name`, `hashed_password`, `role` (`admin`/`member`), `is_active`, `created_at`, `updated_at`.
2. `rooms`: `id`, `user_id` (FK), `name`, `floor`, `room_type`, `target_temperature`, `is_occupied`, `created_at`.
3. `devices`: `id`, `room_id` (FK), `name`, `device_type` (`light`, `ac`, `fan`, `lock`, `camera`, `plug`, `curtain`, `thermostat`), `protocol` (`mqtt`, `http`, `simulator`), `hardware_id` (unique), `mqtt_topic`, `is_online`, `is_on`, `state_payload` (JSONB/JSON), `power_watts`, `manual_override_until`, `last_seen_at`, `created_at`, `updated_at`.
4. `sensors`: `id`, `room_id` (FK), `device_id` (nullable FK), `name`, `sensor_type` (`temperature`, `humidity`, `light_lux`, `occupancy`, `motion`, `smoke`, `gas`, `power`), `unit`, `hardware_id` (unique), `mqtt_topic`, `current_value`, `is_online`, `last_reading_at`, `created_at`.
5. `sensor_readings` (Ambient Telemetry): `id`, `sensor_id` (FK, indexed), `value`, `raw_payload` (JSON), `recorded_at` (indexed).
6. `automation_rules`: `id`, `user_id` (FK), `name`, `description`, `is_enabled`, `trigger_type` (`sensor`, `time`, `occupancy`, `device_state`, `safety`), `conditions` (JSON), `actions` (JSON), `cooldown_seconds`, `priority`, `respect_manual_override`, `last_triggered_at`, `created_at`, `updated_at`.
7. `automation_executions`: `id`, `rule_id` (FK), `status` (`executed`, `skipped_cooldown`, `skipped_override`, `conflict_resolved`, `failed`), `trigger_context` (JSON), `actions_taken` (JSON), `error_message`, `executed_at` (indexed).
8. `device_events` (Historical Events): `id`, `device_id` (FK, indexed), `event_type`, `source` (`user`, `automation`, `ai_agent`, `simulator`, `mqtt`), `previous_state` (JSON), `new_state` (JSON), `created_at` (indexed).
9. `notifications`: `id`, `user_id` (FK, indexed), `category` (`info`, `automation`, `safety`, `energy`, `system`), `severity` (`low`, `medium`, `high`, `critical`), `title`, `message`, `is_read`, `source_agent`, `created_at`.
10. `agent_interactions` (Memory & Audit): `id`, `user_id` (FK), `command_text`, `input_mode` (`text`, `voice`), `intent`, `agents_invoked` (JSON), `plan_summary`, `response_text`, `actions_executed` (JSON), `used_llm`, `latency_ms`, `created_at`.

---

## 7. Backend & API Requirements

Base prefix: `/api/v1`
- `GET /health` — DB, Redis, MQTT, Simulator, AI readiness check.
- `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `GET /api/v1/auth/me`.
- `GET/POST/PATCH/DELETE /api/v1/rooms`.
- `GET/POST/PATCH/DELETE /api/v1/devices`, `POST /api/v1/devices/{id}/control`, `GET /api/v1/devices/{id}/events`.
- `GET/POST/DELETE /api/v1/sensors`, `POST /api/v1/sensors/{id}/readings`, `GET /api/v1/sensors/{id}/history`.
- `GET/POST/PATCH/DELETE /api/v1/automations`, `POST /api/v1/automations/{id}/toggle`, `POST /api/v1/automations/{id}/run`, `GET /api/v1/automations/executions`.
- `GET/POST /api/v1/notifications`, `PATCH /api/v1/notifications/{id}/read`, `POST /api/v1/notifications/read-all`.
- `POST /api/v1/ai/command`, `GET /api/v1/ai/history`, `GET /api/v1/ai/insights/energy`, `GET /api/v1/ai/insights/safety`, `GET /api/v1/ai/weather`.
- `GET /api/v1/simulator/status`, `POST /api/v1/simulator/toggle`, `POST /api/v1/simulator/sensor-override`, `POST /api/v1/simulator/trigger-event`, `POST /api/v1/simulator/device-connectivity`.
- `WS /ws/live` — Broadcasts real-time `sensor_reading`, `device_state`, `automation_executed`, `notification`, and `simulator_status` events.

---

## 8. Frontend Development Requirements

- Visual identity: Clean, modern ambient dark/light adaptive smart-home command center ("Ambient Maestro") using Tailwind CSS + shadcn/ui + Lucide icons + Framer Motion + Recharts.
- Pages:
  - `/login` & `/register`
  - `/` (Main Dashboard: live KPIs, ambient room overview, quick device toggles, AI Maestro command bar + voice mic, live sensor chart, recent notifications & automation log)
  - `/rooms` (Room management + per-room ambient summary and device list)
  - `/devices` (Device registry, live control sliders/toggles, online/offline status, event history)
  - `/sensors` (Live telemetry cards + Recharts historical trends)
  - `/automations` (Visual rule builder with React Hook Form + Zod, enable/disable, test trigger, execution log)
  - `/ai` (Multi-agent command console, voice input, agent execution trace showing which of the 8 agents participated, energy & safety recommendations, weather context)
  - `/simulator` (Dedicated IoT Simulator control panel: start/stop, inject sensor spikes/drops, trigger motion/smoke/occupancy, disconnect/restore devices)
  - `/activity` & `/settings` (Notifications, device events, system health & protocol status)

---

## 9. IoT Integration Requirements

- MQTT topic schema:
  - `ambient/devices/{hardware_id}/command` (Backend → ESP32/Simulator)
  - `ambient/devices/{hardware_id}/state` (ESP32/Simulator → Backend)
  - `ambient/sensors/{hardware_id}/telemetry` (ESP32/Simulator → Backend)
  - `ambient/devices/{hardware_id}/status` (LWT `online`/`offline`)
- Modular `IoTSimulator` generates smooth, realistic diurnal/environmental drift (temperature, humidity, lux, occupancy, motion, power) every configurable interval, respects manual overrides, supports disconnecting/reconnecting devices, and routes updates through the exact same ingestion pipeline as MQTT hardware so Automation Rules & WebSockets respond identically.

---

## 10. AI Integration Requirements

- LangGraph `StateGraph` implementing all 8 documented agents:
  1. **Supervisor Agent**: Routes intent and coordinates sub-agents.
  2. **Planner Agent**: Breaks multi-step user goals (e.g., "Movie night" or "I'm leaving home") into ordered validated steps.
  3. **Device Agent**: Maps rooms/devices safely and validates state payloads before execution.
  4. **Weather Agent**: Fetches live/cached outdoor weather context for HVAC/lighting decisions.
  5. **Memory Agent**: Recalls user preferences and past commands (ChromaDB if enabled + PostgreSQL fallback).
  6. **Notification Agent**: Emits structured alerts and summaries.
  7. **Energy Optimization Agent**: Computes standby/HVAC savings and recommends/executes eco actions.
  8. **Safety Monitoring Agent**: Evaluates smoke, gas, abnormal temperature, and lock states; blocks unsafe commands and raises critical alerts.
- Uses **Gemini 2.5 Pro** (Supervisor/Planner/Reasoning) and **Gemini 2.5 Flash** (fast intent/device/notification extraction) when `GEMINI_API_KEY` is configured, and falls back seamlessly to a deterministic NLP/rule parser when `GEMINI_API_KEY` is omitted or unreachable.

---

## 11. Environment Variable & Security Requirements

- **Never** hardcode secrets or expose private keys to `NEXT_PUBLIC_*`.
- Startup validation in `backend/app/core/config.py`: refuses insecure production JWT secrets, warns cleanly when optional `GEMINI_API_KEY`, `MQTT_BROKER_HOST`, or `CHROMA_PERSIST_DIR` are unconfigured, and degrades gracefully.
- `.gitignore` excludes `.env`, `.env.*`, `!.env.example`, `!.env.local.example`, `node_modules/`, `.venv/`, `.next/`, `*.db`, `*.sqlite*`, logs, and build artifacts.

---

## 12. Testing & Verification Strategy

1. **Backend Unit & Integration Tests (`pytest`):** Auth, Room/Device CRUD, Sensor ingestion, Automation rule evaluation (cooldown, manual override, conflict handling), IoT Simulator state transitions, AI Agent orchestration (fallback + mocked/structured validation), and `/health`.
2. **Static Verification:** Python syntax/import/lint checks; Frontend `npm run lint`, `npx tsc --noEmit`, and `npm run build`.
3. **Browser & E2E Verification:** Launch PostgreSQL, Redis, Mosquitto (via Docker Compose), FastAPI backend, and Next.js frontend; verify UI rendering, auth flow, simulator sensor generation → backend ingestion → WebSocket UI update → automation rule trigger → device state change → execution history log, with zero console/network errors.

---

## 13. Deployment Strategy

- **Local:** `docker-compose.yml` orchestrating `postgres` (`5433`), `redis` (`6380`), `mosquitto` (`1883`/`9001`), `backend` (`8000`), and `frontend` (`3000`).
- **Cloud (per `docs/Tech Stack.md`):**
  - Frontend → Vercel (`deployment/vercel.json`)
  - Backend + Automation Worker + MQTT Client → Railway (`backend/Dockerfile`, `deployment/railway.toml`)
  - Database → Neon PostgreSQL (`DATABASE_URL`)
  - Redis → Upstash (`REDIS_URL`)
  - MQTT Broker → Railway container or Raspberry Pi running Mosquitto (`deployment/mosquitto/mosquitto.conf`)

---

## 14. Development Milestones

- **Milestone 0:** Workspace discovery & `RECOVERY_REPORT.md`
- **Milestone 1:** `IMPLEMENTATION_PLAN.md` & `ARCHITECTURE.md`
- **Milestone 2:** `.gitignore`, `.env*.example`, local Docker infra (Postgres, Redis, Mosquitto)
- **Milestone 3:** Backend core, DB models, Alembic migrations, Auth, CRUD APIs, WebSockets
- **Milestone 4:** IoT MQTT bridge, ESP32 firmware (`hardware/`), and modular IoT Simulator
- **Milestone 5:** Ambient Automation Engine & 8-Agent LangGraph AI Layer
- **Milestone 6:** Next.js 15 Frontend recovery & full backend/WS integration
- **Milestone 7:** Pytest suite, build/typecheck, live Browser E2E verification, `DEPLOYMENT.md`, GitHub sync preparation
