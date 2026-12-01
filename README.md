# Ambient Home Automation Maestro

## Overview

Ambient Home Automation Maestro is an AI-powered smart home operating system that combines Multi-Agent AI, IoT, and Natural Language Understanding.

## Features

- AI Agents (LangGraph multi-agent orchestration: Supervisor, Planner, Device, Weather, Memory, Notification, Energy Optimization, Safety Monitoring)
- Voice Assistant (Web Speech API + natural-language command pipeline)
- Smart Automation (Sensor, occupancy, device-state, time-range & safety rules with cooldowns, conflict resolution, and manual override protection)
- IoT Device Control (Mosquitto MQTT bridge for ESP32 + modular live IoT Simulator + WebSocket updates)
- Energy Optimization (Live wattage tracking & idle-load recommendations)
- Security Monitoring (Smoke/gas/high-temp/offline & lock posture alerts)

## Project Status

🟢 Core Recovery & Reconstruction Complete — Verified via Pytest, Next.js Build, and Live Browser E2E Testing

## Folder Structure

- `frontend/` — Next.js 15, React 19, TypeScript, Tailwind CSS, shadcn/ui, Framer Motion, React Hook Form, Zod, Recharts
- `backend/` — FastAPI, SQLAlchemy, Alembic, Pydantic, Uvicorn, LangGraph, LangChain, Gemini 2.5 Pro/Flash, paho-mqtt, pytest
- `docs/` — Original project documentation (`Problem Statement.md`, `Requirements.md`, `Architecture.md`, `Tech Stack.md`, `Meeting Notes.md`)
- `hardware/` — ESP32 Mosquitto MQTT firmware (`esp32_maestro_node.ino`) & wiring specification
- `deployment/` — Mosquitto broker config, Vercel config, and Railway config

## Quick Start (Local Development)

See [DEPLOYMENT.md](./DEPLOYMENT.md) for full local and cloud deployment details, and [ARCHITECTURE.md](./ARCHITECTURE.md) for system topology and environment variables.

```bash
# 1. Copy environment templates
cp .env.example .env
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env.local

# 2. Start PostgreSQL (5433), Redis (6380), and Mosquitto (1883/9001)
docker compose up -d postgres redis mosquitto

# 3. Run migrations, seed demo data, and start FastAPI backend
cd backend
.venv/bin/alembic upgrade head
PYTHONPATH=. .venv/bin/python -m scripts.seed
PYTHONPATH=. .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000

# 4. Start Next.js frontend (in a second terminal)
cd frontend
npm run dev
```

Open `http://localhost:3000` and register a new user, or (for **local development only**) sign in with the seeded demo account created by `scripts/seed.py` (`maestro@ambient.home` / `Maestro123!`). Never use seeded development credentials in staging or production.

## Team

College Major Project
