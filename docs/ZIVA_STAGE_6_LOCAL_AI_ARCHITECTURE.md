# Ziva Stage 6 — Hybrid Local Open-Weight AI Architecture

## 1. Strategic Architecture

Ziva preserves the complete FastAPI + SQLAlchemy + 8-Agent LangGraph + MQTT/IoT Simulator + 31-Tool Engine foundation while supporting **local-first quantized open-weight inference** via Ollama (`qwen3:4b-instruct`) alongside optional cloud Google Gemini (`gemini-3.8-flash`) and rule-based deterministic failover.

```text
User Input (/ws/voice or POST /api/v1/ai/chat or POST /api/v1/ai/command)
       │
       ▼
ConversationEngine / LangGraph 8-Agent Maestro
       │
       ▼
ProviderManager (Local-First / Cloud-First / Hybrid Policy)
   ├── [Mode: local]  ──▶ Ollama (qwen3:4b-instruct @ 127.0.0.1:11434) ──▶ DeterministicFallback (honest notice)
   ├── [Mode: hybrid] ──▶ Primary (ollama or gemini)
   │                        ├── If ollama primary + AI_CLOUD_FALLBACK_ENABLED=false ──▶ DeterministicFallback
   │                        ├── If ollama primary + AI_CLOUD_FALLBACK_ENABLED=true  ──▶ Gemini -> OpenRouter -> Deterministic
   │                        └── If gemini primary ──▶ Gemini -> OpenRouter -> Ollama -> Deterministic
   └── [Mode: cloud]  ──▶ Gemini -> OpenRouter -> DeterministicFallback
       │
       ▼ (Max 4 rounds, Pydantic-validated ToolCallSpecs only)
ToolExecutor (`backend_verified_confirmation=False` enforced for all LLM calls)
   ├── Ordinary tools ──▶ control_device() -> DeviceEvent + Redis + MQTT + /ws/live
   └── Sensitive tools (unlock lock / disarm alarm / camera) ──▶ arms bound `pending_confirmation` (`confirmation_required=True`)
                                                                    │
                                                                    ▼ (Next turn: Confirm / Cancel in Ziva UI)
                                                       _handle_pending_confirmation (ziva_safety_guard)
                                                       verifies user_id + session_uuid + expires_at + device_id + mismatch + single-use
```

---

## 2. Operating Modes & Privacy Guarantees

| Mode | Configuration Pattern | Behavior | Privacy Boundary |
| --- | --- | --- | --- |
| **Local-First (Private)** | `operating_mode="local"` or `AI_PRIMARY_PROVIDER="ollama"` + `AI_CLOUD_FALLBACK_ENABLED=false` | Uses local Ollama `qwen3:4b-instruct`; degrades to local `DeterministicProvider` with explicit unavailable notice if offline | Zero prompts leave workstation |
| **Hybrid (Local -> Cloud)** | `AI_PRIMARY_PROVIDER="ollama"` + `AI_CLOUD_FALLBACK_ENABLED=true` | Local Ollama handles ordinary turns free; cloud Gemini/OpenRouter used only on local outage/escalation (if keyed) | Enforces `AI_DAILY_REQUEST_LIMIT=40` & `AI_ALLOW_PAID_MODELS=false` |
| **Cloud-First (Hybrid Failover)** | `AI_PRIMARY_PROVIDER="gemini"` + `OLLAMA_ENABLED=true` | Prefers Gemini `gemini-3.8-flash`, fails over to OpenRouter `:free`, then local Ollama, then deterministic | Serverless-safe (Ollama auto-disabled when `VERCEL=1`) |

---

## 3. Process Isolation, Safety Hardening & 6 GB VRAM Workstation Design

- **Decoupled Worker:** Ollama (`v0.40.21`) runs as an isolated user-space process on `127.0.0.1:11434` (`cuda_v12` on Quadro P3200), keeping FastAPI workers lightweight and Vercel serverless bundles small.
- **Qwen3 Safeguards (`backend/app/ai/providers/ollama.py`):**
  - Automatically omits `think` on `instruct` tags (`qwen3:4b-instruct`) while handling `OLLAMA_THINK_LEVEL` + `<think>...</think>` stripping on thinking tags (`qwen3:4b`), and raises `ProviderUnavailableError` (`502`) on empty truncated output.
  - Recovers Qwen XML `<tool_call>{...}</tool_call>` payloads if emitted instead of structured `message.tool_calls`.
  - Uses `OLLAMA_NUM_CTX=8192` (`3,697.9 MiB` resident / `3,829 MiB` peak VRAM on Quadro P3200 `6,144 MiB`) and `OLLAMA_TIMEOUT_SECONDS=90.0`.
- **LLM-Unbypassable Safety Confirmation (`tool_executor.py` & `conversation_engine.py`):**
  - Tool calls cannot self-authorize sensitive unlock/disarm actions even if an LLM passes `confirmed=true`.
  - Pending confirmations stamp `confirmation_id`, `user_id`, `session_uuid`, `created_at`, and `expires_at` (180s TTL), reject cross-user/cross-session/expired/different-device confirmation attempts, clear pending state after one decision to prevent replay, and surface target device details in `ZivaSpeechPanel`.
- **Unified LangGraph Preservation (`backend/app/agents/maestro_graph.py`):** All 8 agents (`SupervisorAgent`, `MemoryAgent`, `WeatherAgent`, `PlannerAgent`, `SafetyMonitoringAgent`, `EnergyOptimizationAgent`, `DeviceAgent`, `NotificationAgent`) remain active; `PlannerAgent` routes through `ProviderManager`.
