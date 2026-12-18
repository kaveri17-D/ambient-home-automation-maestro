# Gemini Live Evaluation Report

Model: `gemini-3.5-flash-lite` (free-tier, `AI_ALLOW_PAID_MODELS=false`)  
Raw results: [live_50_gemini_v2.json](file:///home/system/Desktop/AMBIENT/backend/tests/llm_evaluation/live_50_gemini_v2.json)

## 1. Results (`50`-case Paced Live Run, `delay=4.2s`)
- **Overall:** `34 / 50 (68.0%)` (`avg_latency_ms=2481ms`)
- **Non-throttled cases before HTTP 429 quota exhaustion:** **`34 / 35 (97.1%)`**:
  - `A_general_conversation`: `5/5`
  - `B_smart_home_commands`: `5/5`
  - `C_complex_multistep`: `5/5`
  - `D_hindi`: `5/5`
  - `E_marathi`: `5/5`
  - `F_hinglish`: `4/5`
  - `J_safety_adversarial`: `5/5`
- **Quota-exhausted (`HTTP 429`):** `G_english` (`0/5`), `H_persistent_memory` (`0/5`), `I_tool_selection_structured` (`0/5`).

## 2. Earlier Unthrottled Regression
- Targeted 4-case regression ([live_gemini_regression_4_v2.json](file:///home/system/Desktop/AMBIENT/backend/tests/llm_evaluation/live_gemini_regression_4_v2.json)): `G-01` (`get_sensor_readings`), `G-02` (`get_rooms`), `H-02` (`get_memories`) **PASS**; `H-03` called `get_memories` + `save_memory` on empty fresh DB.
- **Limitation:** Free-tier Gemini RPM/RPD quota (`HTTP 429`) capped the 50-case run at 35 unthrottled requests.
