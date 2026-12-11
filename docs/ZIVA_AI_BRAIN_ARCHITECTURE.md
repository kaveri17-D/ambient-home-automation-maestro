# Ziva AI Brain — Stage 5 Architecture

## 1. Overview

Stage 5 upgrades Ziva from a rule-based command router (`route_smart_home_tools` + single-shot JSON fallback) to a free-tier-first conversational multi-provider AI brain while keeping 100% compatibility with existing endpoints (`/api/v1/voice/chat`, `/ws/voice`, `/api/v1/ai/command`), all 8 LangGraph agents, and Vercel serverless limits (< 500 MB Python bundle).

```
User (Text or Mic) ──▶ Frontend ZivaSpeechPanel (/ws/voice or POST /api/v1/ai/chat)
                                 │
                                 ▼
                    Stage 5 ConversationEngine (backend/app/ai/conversation_engine.py)
                      ├── 1. Input & Speech Pipeline (VAD -> ASR -> Language ID -> Normalize)
                      ├── 2. ContextManager (Session Ownership + Rolling Summary + Redaction + Coreference)
                      ├── 3. Safety Confirmation Check (pending_confirmation yes/no guard)
                      └── 4. ProviderManager Priority Chain (Free Tier Only)
                                 │
              ┌──────────────────┼──────────────────┬──────────────────┐
              ▼                  ▼                  ▼                  ▼
        Google Gemini       OpenRouter          Local Ollama      Deterministic
      (gemini-3.8-flash)   (:free models)        (qwen3:4b)       (Stage 3/4 Router)
              │                  │                  │
              └──────────────────┴──────────────────┘
                                 │ Multi-round Native Function Calling (max 4 rounds)
                                 ▼
                  ToolExecutor (Pydantic Validation + User Ownership + Capability & Safety Guards)
                      ├── Smart Home (rooms, devices, control_device, scenes, automations, insights)
                      ├── Productivity (ZivaReminder, ZivaAlarm, ZivaTimer, ZivaTask tables)
                      ├── Conversation (time, session context, language pinning, clarification)
                      └── Information (Open-Meteo weather, AST calculator, unit converter, lexicon)
```

---

## 2. Core Modules (`backend/app/ai/`)

| Module | Responsibility |
| --- | --- |
| `base.py` | `BaseAIProvider` ABC + explicit typed exceptions (`QuotaExhaustedError`, `PaidModelBlockedError`, `ProviderUnavailableError`). |
| `schemas.py` | Internal `LLMMessage`, `ToolCallSpec`, `ToolExecutionResult`, `LLMProviderResult` + REST `AIChatRequest`, `AIChatResponse`. |
| `usage_tracker.py` | Thread-safe daily UTC request budget, token counters (`prompt`/`completion`), error & latency telemetry, quota cooldowns. |
| `provider_factory.py` | `ProviderManager`: builds enabled providers, enforces `AI_ALLOW_PAID_MODELS=false`, checks `AI_DAILY_REQUEST_LIMIT`, routes failover cleanly. |
| `providers/gemini.py` | Official Gemini REST client (`generateContent` & `streamGenerateContent?alt=sse`), `x-goog-api-key` auth, native `functionDeclarations`, bounded exponential backoff retries. |
| `providers/openrouter.py` | OpenAI-compatible secondary fallback strictly enforcing `:free` suffix, handles HTTP `401`, `402`, `429`, `5xx`. |
| `providers/ollama.py` | Private local inference adapter (`qwen3:4b`), auto-disabled on Vercel serverless, `/api/tags` health check. |
| `providers/deterministic.py` | Wraps existing `route_smart_home_tools` + `DeterministicMultilingualLLMAdapter`; never claims `used_remote_llm=true`. |
| `tool_registry.py` | 31 registered Pydantic-validated tools exported to cross-provider JSON schemas. |
| `tool_executor.py` | Authorizes every ID against authenticated `user_id`, verifies device capabilities, enforces confirmations for sensitive actions (`lock` unlock / `alarm`/`camera` disarm). |
| `context_manager.py` | Rolling turn window (`6` recent turns + `8` bullet summary), secret/token redaction, privacy-safe snapshots, pronoun/room carry-over & `"Marathi madhe bol"` language switching. |
| `conversation_engine.py` | Orchestrates input ingestion, confirmation follow-ups, multi-round tool loop, failover, TTS synthesis, and `VoiceTurn` persistence. |

---

## 3. Reused Components

- `app.voice.conversation.memory.process_voice_chat_turn` delegates directly to `run_ai_conversation_turn`, unifying `/api/v1/ai/chat`, `/api/v1/voice/chat`, and `/ws/voice`.
- `app.services.device_service.control_device` executes every smart-home state transition, persists `DeviceEvent`, publishes MQTT (when enabled), and broadcasts `/ws/live` WebSocket updates.
- `app.agents.insights` & `app.agents.weather_tool` remain shared with the 8-agent LangGraph `maestro_graph.py` pipeline (`/api/v1/ai/command`).
