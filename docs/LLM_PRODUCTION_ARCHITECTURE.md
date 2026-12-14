# Ziva LLM Production Architecture

- **Hybrid Local-First Routing (`provider_factory.py`):**
  - Supports `AI_PRIMARY_PROVIDER`, `AI_FALLBACK_PROVIDER`, `AI_LOCAL_PROVIDER`, `AI_LOCAL_ONLY`, `AI_ALLOW_CLOUD_FALLBACK`, `AI_ALLOW_PAID_MODELS=false`, `AI_REQUEST_TIMEOUT_SECONDS`, `OLLAMA_TIMEOUT_SECONDS`, and `AI_MAX_RETRIES`.
  - When `AI_LOCAL_ONLY=true` or `operating_mode="local"`, cloud providers (`gemini`, `openrouter`) are strictly excluded (`test_local_only_policy_and_circuit_breaker`).
- **Resilience & Observability:**
  - Per-provider `_ProviderCircuitBreaker` (3 failures -> open for 30s) + bounded exponential-backoff retries (`test_provider_retry_and_recovery`).
  - Structured telemetry emitted via `ziva.ai.telemetry` (`usage_tracker.py`) with `correlation_id`, `provider`, `model`, `latency_ms`, `prompt_tokens`, and `completion_tokens`.
- **Context & Tool Optimization:**
  - `select_tools_for_turn(..., compact=True)` reduces local 4B prompt tokens from `4,743` to `1,535` (`-67.6%`) and latency from `4,470 ms` to `1,575 ms` (`-64.8%`).
