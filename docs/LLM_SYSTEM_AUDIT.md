# Ziva LLM System Audit

**Audit Date:** 2026-12-14  
**Scope:** `backend/app/ai/`, LangGraph `maestro_graph.py`, 40 registered tools, `OllamaProvider`, `GeminiProvider`, `OpenRouterProvider`, `context_manager.py`, `conversation_engine.py`, `tool_executor.py`, `usage_tracker.py`.

## 1. Existing Architecture Strengths
- **Multi-Provider Abstraction:** Clean `BaseAIProvider` (`base.py`) + `ProviderManager` (`provider_factory.py`) supporting `ollama` (`qwen3:4b-instruct`), `gemini` (`gemini-3.5-flash-lite`), `openrouter` (`:free` only), and `deterministic` fallback.
- **Tool Calling & Safety:** 40 tools in `tool_registry.py` with Pydantic argument validation in `tool_executor.py`, plus user/session/TTL-bound `_handle_pending_confirmation` in `conversation_engine.py`.
- **Context & Privacy:** `context_manager.py` scrubs secrets (`redact_sensitive_text`), enforces user/household isolation (`load_privacy_safe_home_snapshot`), and bounds history (`MAX_RECENT_TURNS = 6`, `MAX_SUMMARY_ITEMS = 8`).

## 2. Audit Findings & Remediation Plan

| ID | Severity | Finding | Evidence | Remediation |
|---|---|---|---|---|
| **A1** | High | Missing `AI_LOCAL_ONLY` hard-block, `AI_MAX_RETRIES`, and per-provider circuit breaker in `ProviderManager` | `backend/app/core/config.py`, `backend/app/ai/provider_factory.py` | Add `AI_LOCAL_ONLY`, `AI_ALLOW_CLOUD_FALLBACK`, `AI_MAX_RETRIES`, and `CircuitBreaker` per provider so local-only never leaks data to cloud and outages recover cleanly. |
| **A2** | High | Missing post-generation execution-result grounding guard | `backend/app/ai/conversation_engine.py` | Add deterministic `_enforce_execution_grounding()` checking `parsed_results` so failed/timed-out mutating tools can never be reported as succeeded. |
| **A3** | High | Indirect prompt injection exposure via retrieved memories in system prompt | `backend/app/ai/conversation_engine.py` (`_build_system_prompt`) | Sanitize/frame `durable_memories` and `recent_turns` as untrusted data (`sanitize_untrusted_context()`). |
| **A4** | Medium | Telemetry lacks structured correlation ID, TTFT, error category, and fallback activation logging | `backend/app/ai/usage_tracker.py` | Extend `usage_tracker.py` with correlation-ID-tagged structured AI telemetry (redacting secrets/raw PII). |
| **A5** | Medium | Full 40-tool schema (~19 KB) sent on every turn increases local 4B prompt latency | `backend/app/ai/tool_registry.py` | Add optional compact/core tool selection helper for simple single-device/chat turns while preserving all 40 tools for complex/multi-intent turns. |
