# Ziva Stage 7 — Neural TTS Evaluation (`TTS_EVALUATION.md`)

**Evaluation Date:** 2026-12-14  
**Constraint:** All local TTS inference runs on **CPU (`0 MB` VRAM)** so the 6 GB NVIDIA Quadro P3200 remains dedicated to `qwen3:4b-instruct` via Ollama.

---

## 1. Measured Local TTS Comparison (English, Hindi, Marathi)

| Engine / Voice | License | Language | Load Time | Synth Latency | Duration | RTF | Energy VAD | Process RSS | VRAM |
|---|---|---|---|---|---|---|---|---|---|
| **`piper-onnx` (`en_US-lessac-medium`)** | MIT | `en-IN` | `355.5 ms` | **`79.8 ms`** | `1.451 s` | `0.055` | `True` | `905.8 MB` | `0 MB` |
| **`piper-onnx` (`hi_IN-rohan-medium`)** | MIT | `hi-IN` | `338.1 ms` | **`143.7 ms`** | `2.868 s` | `0.050` | `True` | `987.5 MB` | `0 MB` |
| **`facebook/mms-tts-mar`** | CC-BY-NC 4.0 | `mr-IN` | `809.0 ms` | **`600.5 ms`** | `2.128 s` | `0.282` | `True` | `1,227.0 MB` | `0 MB` |
| **`espeak-ng` (baseline)** | GPLv3 | `en-gb` | `0 ms` | `11.3 ms` | `1.654 s` | `0.007` | `True` | minimal | `0 MB` |
| **`espeak-ng` (baseline)** | GPLv3 | `hi` | `0 ms` | `11.3 ms` | `2.256 s` | `0.005` | `True` | minimal | `0 MB` |
| **`espeak-ng` (baseline)** | GPLv3 | `mr` | `0 ms` | `9.7 ms` | `1.664 s` | `0.006` | `True` | minimal | `0 MB` |

### Other Candidates Evaluated
- **`ai4bharat/IndicF5` & `ai4bharat/indic-parler-tts` (used by VEXYL-TTS):** Both are `gated=auto` on Hugging Face (blocked without `HF_TOKEN` + terms acceptance), and `indic-parler-tts` / 3B Indic TTS models exceed safe co-hosting VRAM alongside `qwen3:4b-instruct` on 6 GB Quadro P3200. Supported via `HTTPTTSAdapter` (`VOICE_TTS_ENDPOINT`).
- **`Kokoro-82M` (`kokoro-onnx`):** Does not support Marathi; skipped downloading `300+ MB` model artifacts in favor of **Piper ONNX** (already cached, MIT, `80–144 ms` EN/HI) + **`facebook/mms-tts-mar`** (already cached, `600 ms` Marathi).

---

## 2. Selected Implementation (`NeuralLocalTTSAdapter`)

Implemented in [tts_adapter.py](file:///home/system/Desktop/AMBIENT/backend/app/voice/text_to_speech/tts_adapter.py):
- **English (`en-IN`, `en-US`, `en-GB`):** `piper-tts` (`en_US-lessac-medium`, reports `provider="piper_onnx"`).
- **Hindi (`hi-IN`, `hi-en`):** `piper-tts` (`hi_IN-rohan-medium`, reports `provider="piper_onnx"`).
- **Marathi (`mr-IN`, `mr-en`):** `facebook/mms-tts-mar` (reports `provider="mms_tts_mar"`).
- **Honest Fallback:** If cached neural models or heavy local packages are unavailable (including on Vercel Serverless `VERCEL=1`), falls back to `EspeakLocalTTSAdapter` (`provider="espeak-ng"`) or `TextOnlyFallbackTTSAdapter` (`provider="none"`) without claiming neural output.
