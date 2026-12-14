# Ziva LLM Model Benchmarks

**Hardware:** NVIDIA Quadro P3200 Mobile (`6,144 MiB` VRAM, `6,062 MiB` free), Intel i7-8850H, `14 GiB` RAM (`7.4 GiB` available), `271 GB` disk free.

## 1. Measured Model Comparison (5-Prompt Multilingual + Tool-Calling Probe)

| Model | Runtime | Quantization / Size | VRAM Used | Tool Schema Mode | Avg Prompt Tokens | Avg Latency | Tool Accuracy | Notes |
|---|---|---|---|---|---:|---:|---:|---|
| `qwen3:4b-instruct` | Local Ollama | Q4_K_M (`2.50 GB`) | `3,829 MiB` | Full (40 tools) | `4,743` | `4,470 ms` | `2/5 (40%)` | Over-calls `get_devices`; crashes if `num_ctx=4096` (`4601 > 4096`). |
| `qwen3:4b-instruct` | Local Ollama | Q4_K_M (`2.50 GB`) | `3,829 MiB` | Compact (8 core tools) | `1,535` | `1,575 ms` | `4/5 (80%)` | `~27–29 tok/s` warm (`953–1,021 ms`); missed Romanized Marathi (`MR_light`). |
| `gemini-3.5-flash-lite` | Google Gemini API | Cloud Free Tier | `0 MiB` | Full (40 tools) | `4,009` | `1,326 ms` | `5/5 (100%)` | Passed EN, HI, MR, Hinglish, and Safety Unlock on first turn. |

## 2. Selection Decision
- **Local-First Winner:** `qwen3:4b-instruct` (`Q4_K_M`, `num_ctx=8192`) with **intent-routed compact tool subsetting** (reduces prompt tokens by `67.6%` and latency by `64.8%`, doubling first-turn tool accuracy from `40%` to `80%` while staying within `3.83 GB` of `6 GB` VRAM).
- **Cloud Winner:** `gemini-3.5-flash-lite` (`5/5`, `1,326 ms` avg) for Vercel Serverless and complex/Marathi fallback when cloud policy permits.
