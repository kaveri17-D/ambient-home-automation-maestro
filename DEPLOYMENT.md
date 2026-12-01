# Deployment Guide — Ambient Home Automation Maestro

## 1. Architecture & Hosting Compatibility

Per `docs/Tech Stack.md`, production deployment separates stateless frontend rendering from persistent backend, WebSocket, Automation Engine, and MQTT workers:

| Component | Target Platform | Notes |
|---|---|---|
| **Frontend** (`frontend/`) | **Vercel** | Next.js 15 App Router; connects to Railway Backend via `NEXT_PUBLIC_API_URL` & `NEXT_PUBLIC_WS_URL`. |
| **Backend API + AI + Automation Worker** (`backend/`) | **Railway** | Persistent FastAPI + Uvicorn container (`backend/Dockerfile`); hosts REST APIs, `/ws/live` WebSockets, LangGraph agents, and MQTT client. |
| **PostgreSQL** | **Neon PostgreSQL** | Managed serverless PostgreSQL (`DATABASE_URL=postgresql+psycopg://...`). |
| **Redis** | **Upstash Redis** | Managed TLS Redis (`REDIS_URL=rediss://...`). |
| **MQTT Broker** | **Railway Mosquitto / Raspberry Pi** | Eclipse Mosquitto container (`deployment/mosquitto/mosquitto.conf`) or Raspberry Pi edge broker on LAN. |

> **Important:** Persistent MQTT connections, WebSocket fan-out, and background automation loops run inside the Railway backend service — never inside Vercel Serverless Functions.

---

## 2. Local Development Setup

### Prerequisites
- Docker & Docker Compose
- Python 3.11+ (`uv` recommended)
- Node.js 20+ / 22+

### Step 1: Start Infrastructure (PostgreSQL, Redis, Mosquitto)
```bash
cp .env.example .env
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env.local
docker compose up -d postgres redis mosquitto
```
Default local ports (chosen to avoid conflicts with standard `5432`/`6379`):
- PostgreSQL: `localhost:5433`
- Redis: `localhost:6380`
- Mosquitto MQTT: `localhost:1883` (WebSockets `9001`)

### Step 2: Run Database Migrations, Seed & Backend
```bash
cd backend
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/alembic upgrade head
PYTHONPATH=. .venv/bin/python -m scripts.seed
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### Step 3: Run Frontend
```bash
cd frontend
npm install --legacy-peer-deps
npm run dev
```
Open `http://localhost:3000` and register a new account, or (**local development only**) sign in with the seeded development account from `scripts/seed.py` (`maestro@ambient.home` / `Maestro123!`). `seed.py` refuses to seed default credentials when `ENVIRONMENT=production`.

---

## 3. Production Cloud Deployment

1. **Neon PostgreSQL & Upstash Redis:** Provision databases and copy connection strings (`postgresql+psycopg://...` and `rediss://...`).
2. **Railway (Backend):**
   - Deploy from repository using `deployment/railway.toml` / `backend/Dockerfile`.
   - Set environment variables: `ENVIRONMENT=production`, strong `JWT_SECRET_KEY` (`openssl rand -hex 32`), `DATABASE_URL`, `REDIS_URL`, `CORS_ORIGINS` (your Vercel URL), `GEMINI_API_KEY` (optional — deterministic fallback runs if omitted), and `MQTT_*`.
3. **Vercel (Frontend):**
   - Set Root Directory to `frontend`.
   - Set `NEXT_PUBLIC_API_URL=https://<your-railway-domain>` and `NEXT_PUBLIC_WS_URL=wss://<your-railway-domain>/ws/live`.
   - Never expose backend secrets or `GEMINI_API_KEY` in `NEXT_PUBLIC_*` variables.
