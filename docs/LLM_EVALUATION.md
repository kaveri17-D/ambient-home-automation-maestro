# Ziva Stage 2.1 — Multilingual LLM Evaluation (`LLM_EVALUATION.md`)

**Evaluation Status:**
- **Measured Locally:** Stage 1 Multilingual Normalizer + Deterministic Rule Planner across 18 benchmark utterances and 7 multilingual conversational prompts (`en-IN`, `hi-IN`, `mr-IN`, `hi-en`, `mr-en`, Romanized Hindi, Romanized Marathi).
- **Blocked Pending Credentials / GPU Hosting:** Live inference calls to **Gemini 2.5 Flash/Pro** (`GEMINI_API_KEY` unset), **`dheeyantra/dhee-nxtgen-qwen3-indic`**, and **`Qwen3-4B-Instruct`** (`HF_TOKEN` unset; 6 GB Quadro P3200 cannot co-host 4B LLM + ASR + TTS).

---

## 1. Stage 2.1 Measured Local NLU & Tool-Routing Validation

Running `python -m benchmarks.run_stage2_eval` and `python -m benchmarks.run_stage2_1_live` after fixing the `"चालू"` ambiguity:

| Metric | Result | Evidence |
|---|---|---|
| **Language ID Accuracy (18-utterance suite)** | **100.0% (`18/18`)** | `"ज़िवा, बत्ती चालू कर दो"` → `hi-IN`; `"झिवा, बेडरूमचा पंखा चालू कर"` → `mr-IN` |
| **7-Prompt Conversational Suite Lang ID** | **100.0% (`7/7`)** | English, Hindi, Marathi, Hinglish (`hi-en`), Marathi-English (`mr-en`), Romanized Hindi (`hi-IN`), Romanized Marathi (`mr-IN`) |
| **Code-Switch Detection** | **100.0%** | Distinguishes mixed Hinglish / Marathi-English from single-language native/Romanized speech |
| **Tool-Call Accuracy (Without Normalizer)** | `35.71%` (`5/14`) | Unnormalized regional phrases fail English keyword matching |
| **Tool-Call Accuracy (With Normalizer)** | **100.0% (`14/14`)** | `0.204 ms` mean / `0.329 ms` p95 |
| **Observed Edge Case Limitation** | Token remnant in compound Hindi | `"अरे ज़ीवा, पंखा बंद कर दो और तापमान बताओ।"` normalized to `"fan turn off दो और तापमान बताओ।"` (rule `"बंद कर"` left trailing `"दो"`); Stage 3 will normalize `"बंद कर दो"` as a full phrase |

---

## 2. Candidate LLM Comparison (Licensing, VRAM, Costs & Limitations)

| Candidate | Params | License | Code-Switching Risk | VRAM (4-bit / FP16) | Cost / Hosting | Live Status |
|---|---|---|---|---|---|---|
| **`dheeyantra/dhee-nxtgen-qwen3-indic`** | 4B | **Apache 2.0** | Model card warns heavy code-mixing degrades output | `~3–4 GB` (4-bit) / `~8–10 GB` (FP16) | Self-hosted GPU (~$0.25–$0.70/hr L4/A10G) | **Blocked (`HF_TOKEN` / GPU)** |
| **`Qwen3-4B-Instruct-2507`** | 4B | **Apache 2.0** | Strong Hinglish & JSON instruction following | `~2.5–4.0 GB` (4-bit) / `~8–12 GB` (FP16) | Self-hosted GPU (~$0.25–$0.70/hr) | **Blocked (`HF_TOKEN` / GPU)** |
| **Gemini 2.5 Flash / Pro** | Cloud API | Proprietary | Strongest zero-shot Hinglish, Marathi, Romanized text | `0 GB` local | Pay-per-token API cost; requires internet | **Blocked (`GEMINI_API_KEY` missing)** |
| **Stage 1 Normalizer + `maestro_graph.py` Fallback** | Rule/Regex | Project code | Deterministic on smart-home domain; no open-ended chat | `0 GB` | `$0` (runs locally offline) | **Verified (`100%` Lang ID, `100%` tool test)** |

---

## 3. Reproducible Live LLM Benchmark Procedure

To execute the 7 multilingual conversational prompts against live Gemini 2.5 Flash (and inspect response language consistency + latency):
```bash
export GEMINI_API_KEY="<your_gemini_api_key>"
cd backend
PYTHONPATH=. .venv/bin/python -m benchmarks.run_stage2_1_live
```
To benchmark `Dhee-NxtGen-Qwen3-Indic` vs `Qwen3-4B-Instruct-2507` on Hinglish tool-calling without OOM on 6 GB VRAM, serve one 4-bit quantized checkpoint on a remote vLLM/TGI GPU node (24 GB VRAM) or solo-test one `Q4_K_M` GGUF checkpoint (`~3.5 GB`) on the P3200 with `max_model_len <= 4096`.
