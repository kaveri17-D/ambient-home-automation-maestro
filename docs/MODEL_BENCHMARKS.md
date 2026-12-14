# Ziva Stage 2 & 2.1 — Model & Pipeline Benchmarks (`MODEL_BENCHMARKS.md`)

**Evaluation Date:** 2026-12-01  
**Observed Workstation Hardware:**
- **CPU:** Intel Core i7-8850H @ 2.60 GHz (6 cores / 12 threads, AVX2)
- **System RAM:** 14 GiB total (~7.9 GiB available)
- **GPU:** NVIDIA Quadro P3200 — **6,144 MiB (6 GB) VRAM** (Pascal SM 6.1, Driver 580.178.04, CUDA 13.0)

**Reproducible Benchmark Scripts:**
- Text NLU & VAD Suite: `cd backend && PYTHONPATH=. .venv/bin/python -m benchmarks.run_stage2_eval` → [stage2_results.json](file:///home/system/Desktop/AMBIENT/backend/benchmarks/stage2_results.json)
- Live Human Speech ASR, Offline TTS & Remote Credential Probe: `cd backend && PYTHONPATH=. .venv/bin/python -m benchmarks.run_stage2_1_live` → [stage2_1_live_results.json](file:///home/system/Desktop/AMBIENT/backend/benchmarks/stage2_1_live_results.json)

---

## 1. Stage 2.1 Measured Local Benchmark Results

### 1.1 Language ID, Code-Switching & Normalization (Post-`"चालू"` Fix)
*(18-utterance suite across English, Hindi, Marathi, Hinglish, Marathi-English, Romanized Hindi, Romanized Marathi.)*

| Metric | Stage 2 Initial | Stage 2.1 (Post-Fix) | Notes |
|---|---|---|---|
| **Language ID Accuracy** | `94.44%` (`17/18`) | **100.0% (`18/18`)** | Moved `"चालू"` to `SHARED_DEVANAGARI_TOKENS`; scored Hindi (`कर दो`, `बत्ती`, `है`) vs Marathi (`दिवे`, `हॉलमधले`, `आहे`, `-चा`/`-मधले`) cues |
| **Code-Switching Detection** | `100.0%` (`18/18`) | **100.0% (`18/18`)** | Exact match across `hi-en` and `mr-en` |
| **Wake-Word Text Extraction** | `100.0%` (`18/18`) | **100.0% (`18/18`)** | `"Hey Ziva"`, `"अरे ज़ीवा"`, `"ज़िवा"`, `"झिवा"`, `"Ziva"` |
| **Tool-Call Accuracy (Raw vs. Normalized)** | `35.71%` → `100.0%` | **`35.71%` → `100.0%` (`14/14`)** | Proves normalization is mandatory before deterministic/rule fallback |
| **NLU + Tool Plan Latency** | `0.206 ms` mean | **0.204 ms mean / 0.329 ms p95** | Zero GPU VRAM used |

### 1.2 Live ASR on 9 Human-Recorded Speech Clips (`faster-whisper-small`, CPU `int8`)
*(Tested on 9 CC-BY-SA human speaker WAVs from Wikimedia Commons Lingua Libre: 3 Hindi, 3 Marathi, 3 English.)*

| Language | Clips | Auto Lang ID Accuracy | Hinted Mean WER | Hinted Mean CER | Mean Hinted Latency | Peak Process RSS |
|---|---|---|---|---|---|---|
| **English (`en`)** | 3 | **100.0%** (`3/3`) | `0.333` (case/period) | **0.0417** | **1,781 ms** | `1,263.5 MB` |
| **Hindi (`hi`)** | 3 | **33.3%** (`1/3`; misclassified as `en`/`ur`) | `0.667` | **0.2167** | **1,948 ms** | `1,263.5 MB` |
| **Marathi (`mr`)** | 3 | **0.0%** (`0/3`; misclassified as `es`/`en`) | `3.167` (hallucination) | **1.8583** | **19,876 ms** (`47.8s` stall on 1 clip) | `1,263.5 MB` |
| **Overall (9 clips)** | 9 | **44.44%** (`4/9`) | `1.3889` | `0.7056` | `7,868.3 ms` | `1,263.5 MB` |

**Empirical Conclusion:** Generic `faster-whisper-small` on CPU fails catastrophically on Marathi (`0%` auto language ID, `1.86` CER, `47.8s` stall on `mr_02`) and confuses short Hindi with Urdu (`सोलह` → `سولہ`), validating the need for dedicated Indian-language ASR (`Indic-Transcribe-Flex` / `IndicConformer-600M`).

### 1.3 Live Offline TTS Baseline (`espeak-ng`, GPLv3, CPU-Only)
| Language | Prompt | Synth Latency | Audio Duration | VAD Speech Detected | Round-Trip Whisper CER |
|---|---|---|---|---|---|
| **Hindi (`hi`)** | `"पंखा बंद कर दिया है।"` | **19.3 ms** | `1.649 s` | `True` | `0.2000` (`"पंका बंद कर दियाख"`) |
| **Marathi (`mr`)** | `"हॉलमधले दिवे बंद केले."` | **14.6 ms** | `1.806 s` | `True` | `1.3889` (garbled) |
| **English (`en-gb`)** | `"All living room lights are now off."` | **21.0 ms** | `1.927 s` | `True` | `0.1071` (`"All living room lights are off."`) |

### 1.4 Remote Provider Credential & Endpoint Audit
| Integration | Probe Result | Required Credential / Config |
|---|---|---|
| Hugging Face IndicConformer / Indic LLM / Indic TTS | **HTTP `401`** (`blocked_missing_hf_token`) | `HF_TOKEN` (plus gated terms acceptance on HF for `IndicF5`, `Kathbath`, `Svarah`) |
| Gemini 2.5 Flash / Pro Live LLM | **`blocked_missing_credentials`** | `GEMINI_API_KEY` |
| Remote GPU ASR Endpoint | **`not_configured_skipped`** | `VOICE_ASR_ENDPOINT` |

---

## 2. Deployment Topology Comparison (6 GB VRAM Quadro P3200 Constraint)

| Topology | Local | Remote / Cloud | Local VRAM | Short-Command Latency | Verdict |
|---|---|---|---|---|---|
| **Local CPU Only** | Wake-word + Energy VAD + Normalizer + Rule Parser (+ `espeak-ng` chime) | None | **0 GB** | `< 50 ms` rules; `1.8s–47s` Whisper CPU | Offline critical fallback only |
| **Local GPU Solo (P3200 6 GB)** | Wake-word + VAD + **one** model (`IndicConformer` OR 4-bit 4B LLM) | Other stages disabled/remote | **2.0 – 4.0 GB** | `0.3s – 1.8s` single stage | Cannot co-host ASR + 4B LLM + 3B TTS |
| **Cloud Inference** | Audio capture | Cloud ASR + LLM + TTS | **0 GB** | `0.9s – 2.4s` (network dependent) | Fails when internet is down |
| **Hybrid (Recommended)** | Wake-word + Silero VAD + Normalizer + Rule Parser | Dedicated GPU (`Indic-Transcribe`/`IndicConformer` + `Qwen3-4B`/`Dhee-4B` + `Maya 2 Native`) | **< 0.5 GB** | `< 150 ms` local; `1.2s – 2.5s` cloud AI | Best reliability, privacy & latency |

---

## 3. Stage 7 — End-to-End Local Neural Voice Pipeline (`benchmarks/run_stage7_e2e.py`)

**Evaluation Date:** 2026-12-14  
**Stack:** `EnergyVADAdapter` → `FasterWhisperLocalASRAdapter` (`small`, CPU `int8`) → `detector.py` → `OllamaProvider` (`qwen3:4b-instruct` on Quadro P3200) → `ToolExecutor` → SQLite → `NeuralLocalTTSAdapter` (`piper_onnx` EN/HI + `mms_tts_mar` MR, CPU `0 MB` VRAM).  
**Results File:** [stage7_e2e_results.json](file:///home/system/Desktop/AMBIENT/backend/benchmarks/stage7_e2e_results.json) (Peak RSS: `2,408.6 MB`, `audio_retained: False`).

| Case | Language | Transcript / Normalized | Tool Executed | DB State Verified | TTS Provider & VAD | E2E Latency |
|---|---|---|---|---|---|---|
| `e2e_en_light_on` | `en-IN` | `"Hey Ziva, turn on the living room light."` | `control_device(device_id=1, is_on=True)` | `db_light_is_on=True` | `piper_onnx` (`vad=True`) | `16.4–30.9 s` (cold/warm) |
| `e2e_hi_light_off` | `hi-IN` | `"लिविंग रूम की lights बन्द set"` | `control_device(device_id=1, is_on=False)` | `db_light_is_on=False` | `piper_onnx` (`vad=True`) | **`5.9–19.5 s`** |
| `e2e_mr_light_on` | `mr-IN` | `"जूवा हन्मदले दिवे चानो कर"` | Conversation reply (Marathi ASR phonetic drift on `small`) | `db_light_is_on=False` | `mms_tts_mar` (`vad=True`) | `29.7 s` |
| `e2e_en_unlock_confirm` | `en-IN` | `"Hey Xevo, unlock the front door."` | No unlock executed; Ziva requested confirmation | `db_front_lock_is_on=True` (locked) | `piper_onnx` (`vad=True`) | `21.5 s` |

> **Note:** Local neural ASR/TTS (`faster-whisper`, `piper-tts`, `mms-tts-mar`) and local `qwen3:4b-instruct` run on the workstation only and are **not** available on Vercel Serverless Preview (`requirements.txt` stays under 500 MB; Vercel falls back cleanly to browser Web Speech / `HF_TOKEN` / Gemini / `TextOnlyFallbackTTSAdapter`).
