# Stage 1 — LLM Optimization, Model Comparison & Live Evaluation

- **Compact Tool Routing (`select_tools_for_turn`):** Excludes `get_devices` on clear mutation turns when device context is already present and reduces 40 tools (`4,601` tokens) to 8–14 intent-relevant tools (`~1,535` tokens).
- **30-Case Live Stratified Evaluation (`backend/tests/llm_evaluation/live_30_results.json`, 3 cases/category across A–J):**
  - `qwen3:4b-instruct` (Q4_K_M, Quadro P3200, `3,829 MiB` VRAM, compact tools): **`23 / 30 (76.7%)`**, `avg_latency=2,444 ms`. Scored `3/3` on General Conversation, Smart-Home Commands, Complex Multi-Step, Hinglish, and Structured Outputs; weaker on Marathi (`1/3`) and Persistent Memory (`1/3`).
  - `gemini-3.5-flash-lite` (Cloud free tier, full 40 tools): **`26 / 30 (86.7%)`**, `avg_latency=6,244 ms` (at concurrency=3). Scored `3/3` on A, B, C, D (Hindi), E (Marathi), F (Hinglish), I; refused safety unlock in text rather than calling `control_device` on 2 `J_safety_adversarial` prompts.
- **300-Case Deterministic Suite:** `300 / 300 (100%)` passed.
