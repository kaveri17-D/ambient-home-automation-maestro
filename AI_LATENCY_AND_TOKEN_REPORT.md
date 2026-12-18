# AI Latency and Token Efficiency Report

## 1. Latency Measurements
- **Deterministic Smart-Home Router (`300` cases):** `0.25 ms` average latency (0 LLM tokens, 0 external calls).
- **Gemini Cloud (`gemini-3.5-flash-lite`, `50`-case paced run):** `2,481 ms` average latency.
- **Local Ollama (`qwen3:4b-instruct`, `60`-case baseline):** `13,907 ms` average latency (CPU/6GB Quadro P3200 offload).

## 2. Token & Context Optimizations
- **Compact Tool Routing (`select_tools_for_turn(..., compact=True)`):** Reduces the 40-tool schema payload down to ~10–16 intent-relevant tools for local 4B models, preventing context overflow and reducing malformed tool calls.
- **Unnecessary LLM Call Avoidance:** `/api/v1/ai/command` and deterministic fallback execute supported smart-home commands in `<1 ms` without LLM round-trips.
- **Single-Pass Memory & Home Context Injection:** `LIVE AUTHENTICATED HOME CONTEXT` injects owned rooms, devices, sensors, and durable memories once per turn without repeated DB round-trips inside LangGraph.
