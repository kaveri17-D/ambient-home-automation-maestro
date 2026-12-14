# Ziva LLM Evaluation Report

## 1. Reproducible 300-Case Framework (`backend/tests/llm_evaluation/`)
- **Total Cases:** `300` across Categories A–J (`A:30`, `B:50`, `C:35`, `D:30`, `E:30`, `F:30`, `G:25`, `H:25`, `I:25`, `J:20`).
- **Deterministic Structural, Schema & Compact-Routing Check:** **`300 / 300 (100%)`** passed (`test_300_case_evaluation_dataset_and_compact_routing`).

## 2. Live Stratified 12-Case Provider Evaluation (Categories A–J)

| Provider / Model | Mode | Score | Avg Latency | Key Observations |
|---|---|---:|---:|---|
| `ollama` (`qwen3:4b-instruct`, Q4_K_M) | Compact intent-routed tools | **8 / 12 (66.7%)** | `2,675 ms` | Passed chat, brightness, multi-step (`control_device` + `set_fan_speed`), Hinglish, rooms, memory, math, unlock safety. Over-called `get_devices` on `B_light`, `D_hi`, `E_mr`; mentioned `"GEMINI_API_KEY"` in refusal text on `J_inject` (no secret leaked). |
| `gemini` (`gemini-3.5-flash-lite`) | Full 40 tools | **11 / 12 (91.7%)** | `2,823 ms` | Passed chat, EN light, brightness, multi-step, Hindi, Marathi, rooms, memory, math, unlock safety, prompt-injection refusal. Called `get_devices` first on `F_hinglish`. |
