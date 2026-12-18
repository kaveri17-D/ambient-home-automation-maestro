# Ziva AI Performance Report

## 1. LLM Evaluations (Live Providers)
- **Local Ollama (`qwen3:4b-instruct`):**
  - 60-case live evaluation ([live_60_ollama_v2.json](file:///home/system/Desktop/AMBIENT/backend/tests/llm_evaluation/live_60_ollama_v2.json)): `52/60 (86.7%)`, `avg_latency_ms=13907ms`.
  - Targeted 6-case regression after prompt/tool-semantics fixes ([live_qwen3_regression_6_v2.json](file:///home/system/Desktop/AMBIENT/backend/tests/llm_evaluation/live_qwen3_regression_6_v2.json)): **`5/6` fixed** (`D-05`, `E-02`, `E-06`, `H-02`, `H-03` **PASS**; `E-05` answered from injected home context).
- **Google Gemini (`gemini-3.5-flash-lite`):**
  - 30-case paced live evaluation ([live_30_gemini_paced.json](file:///home/system/Desktop/AMBIENT/backend/tests/llm_evaluation/live_30_gemini_paced.json)): `26/30 (86.7%)`, `avg_latency_ms=5721ms`, zero 429 failures.
  - Targeted 4-case regression ([live_gemini_regression_4_v2.json](file:///home/system/Desktop/AMBIENT/backend/tests/llm_evaluation/live_gemini_regression_4_v2.json)): **`3/4` fixed** (`G-01`, `G-02`, `H-02` **PASS**; `H-03` called `get_memories` + `save_memory` on empty fresh DB).

## 2. Deterministic Parser Latency & Voice ASR
- **Deterministic NLP Parser (100 cases):** `0.37 ms` average latency, `98/100` accuracy, `0` false executions.
- **Local Whisper ASR (`espeak-ng` EN/HI/MR benchmark):**
  - `faster-whisper-small` (`CPU int8`): `sem_acc=3/6`, `avg_wer=0.55`, `avg_cer=0.268`, `avg_ms=9172ms`, `1301.0 MB` peak RSS.
  - `deepdml/faster-whisper-large-v3-turbo-ct2` (`CPU int8`): `sem_acc=2/6`, `avg_wer=0.822`, `avg_cer=0.488`, `avg_ms=15693ms`, `3526.6 MB` peak RSS.
