# Ziva Stage 6 — Open-Source Model Evaluation (`Qwen3-4B` & Smaller Variants)

**Target Workstation:** Dell Precision 7730 — Intel Core i7-8850H @ 2.60GHz (12 threads), 14 GiB RAM (`8.9–9.9 GiB` available), NVIDIA Quadro P3200 Mobile (`6,144 MiB` / `6 GB` VRAM, Pascal SM 6.1, Driver `580.178.04`, CUDA `13.0`), 288 GB NVMe free.

---

## 1. Candidate Comparison (Licensing, Quantization, Hardware Fit & Multilingual Support)

| Model | Params | License & Commercial Use | Quantized Size (`Q4_K_M`) | Measured / Est. VRAM (`CUDA0`) | Workstation P3200 (6 GB) Fit | Tool Calling & Indic Findings |
| --- | --- | --- | --- | --- | --- | --- |
| **`Qwen/Qwen3-4B-Instruct-2507`** (`qwen3:4b-instruct` on Ollama) | 4.0B dense | **Apache 2.0** (full commercial permission, zero royalties) | `2.5 GB` download (`3,697.9 MiB` resident w/ `num_ctx=8192`) | **`3,829 MiB` peak measured** | **Fits cleanly on GPU (`62%` VRAM)** | **Winner:** `54.9–62.99 tok/s` cold/warm eval, `11.06 s` mean turn latency (`2.13 s` min), `10/11 (90.9%)` benchmark accuracy, strong EN/HI/MR/Hinglish natural replies + `6/7` tool execution |
| **`Qwen/Qwen3-4B-Thinking-2507`** (`qwen3:4b` default Ollama tag) | 4.0B dense | **Apache 2.0** | `2.32 GiB` (`3,697.9 MiB` resident) | **`3,829 MiB` peak measured** | Fits on GPU (`42.37 tok/s`) | **Slower for smart-home voice:** `34.34 s` mean turn latency because `<think>` consumes up to `1,024` reasoning tokens, starving Hindi/Marathi/Hinglish final output |
| **`Qwen/Qwen3-1.7B`** (`qwen3:1.7b` on Ollama) | 1.7B dense | **Apache 2.0** | `~1.1 – 1.4 GB` est. | `~2.0 – 2.8 GB` est. | High headroom for concurrent CPU/GPU speech | Native Qwen3 tool calling; lower zero-shot Marathi accuracy vs 4B |
| **`Qwen/Qwen3-0.6B`** (`qwen3:0.6b` on Ollama) | 0.6B dense | **Apache 2.0** | `~0.5 GB` est. | `~1.0 – 1.4 GB` est. | Trivial RAM/VRAM | Insufficient Marathi & multi-step reasoning reliability |
| **`dheeyantra/dhee-nxtgen-qwen3-indic`** | 4B | **Apache 2.0** | `~2.6 GB` est. | `~4.0 – 5.2 GB` est. | Fits solo at 4-bit | Model card cautions heavy Hinglish/code-mixed degradation; deferred in favor of `qwen3:4b-instruct` |

---

## 2. Inference Engine & Quantization Decisions

- **Inference Engine (`Ollama v0.40.21` vs in-process Python `transformers`/`llama-cpp-python`):**
  - **Selected:** User-space **Ollama (`v0.40.21`)** bound strictly to `http://127.0.0.1:11434` (`cuda_v12` backend auto-selected for Quadro P3200 Pascal `cc=6.1`).
  - Keeps `backend/.venv` and Vercel serverless dependencies lightweight, provides isolated process lifecycle, supports `/api/chat` native `tool_calls` + NDJSON streaming + `/api/ps` telemetry, and protects against OOM inside FastAPI API workers.
- **Why `qwen3:4b-instruct` (`Q4_K_M`) + `num_ctx=8192`:**
  - Full FP16 `Qwen3-4B` (`~8 GB` + KV cache) exceeds the Quadro P3200's `6,144 MiB` VRAM. `Q4_K_M` fits `100%` inside GPU VRAM (`3,697.9 MiB` loaded / `3,829 MiB` peak) with `num_ctx=8192` so Ziva's home snapshot + 31 tool schemas never truncate (`4096` truncated inputs on longer conversations).
  - Using `qwen3:4b-instruct` instead of `qwen3:4b` (Thinking-2507) cut average latency from **`34.34 s` -> `11.06 s`** (`3.1×` faster) while fixing empty-content responses on Hindi, Marathi, and Hinglish turns.

---

## 3. Selection Summary

- **Primary Local Model:** **`qwen3:4b-instruct`** (`Qwen/Qwen3-4B-Instruct-2507`, `Q4_K_M`, Apache 2.0) — configured as `OLLAMA_MODEL` default in `backend/app/core/config.py`, `.env.example`, and `backend/.env.example`.
- **Empirical Evidence:** See [ZIVA_LOCAL_LLM_BENCHMARK.md](file:///home/system/Desktop/AMBIENT/docs/ZIVA_LOCAL_LLM_BENCHMARK.md).
- **Compact Fallback Reserve:** Keep **`qwen3:1.7b`** documented as the downscale option only if GPU speech models must share the `6 GB` VRAM simultaneously.
