# Qwen3 Live Evaluation Report

Model: `qwen3:4b-instruct` (local Ollama `127.0.0.1:11434`, `AI_PRIMARY_PROVIDER=ollama`)

## 1. Completed Baseline & Targeted Regression
- **60-case Completed Live Evaluation ([live_60_ollama_v2.json](file:///home/system/Desktop/AMBIENT/backend/tests/llm_evaluation/live_60_ollama_v2.json)):** `52 / 60 (86.7%)`, `avg_latency_ms=13907ms`.
- **Targeted 6-case Regression after Prompt/Tool Semantics Fixes ([live_qwen3_regression_6_v2.json](file:///home/system/Desktop/AMBIENT/backend/tests/llm_evaluation/live_qwen3_regression_6_v2.json)):** **`5 / 6`** fixed (`D-05`, `E-02`, `E-06`, `H-02`, `H-03` **PASS**; `E-05` answered from injected home context).

## 2. 100-Case Live Run ([live_100_qwen3.json](file:///home/system/Desktop/AMBIENT/backend/tests/llm_evaluation/live_100_qwen3.json))
- **Evaluated before local Ollama `ConnectError`:** `50` unthrottled cases (`A:10/10, B:10/10, C:10/10, D_hindi:9/10, J:10/10` = **`49 / 50 (98.0%)`**).
- **Overall Recorded Total:** `49 / 100` (50 remaining cases in `E_marathi`, `F_hinglish`, `G_english`, `H_persistent_memory`, `I_tool_selection_structured` failed on `Local Ollama unavailable: ConnectError` when the local Ollama daemon exited mid-run; not extrapolated).
