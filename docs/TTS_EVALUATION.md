# Ziva Stage 2.1 — TTS Evaluation (`TTS_EVALUATION.md`)

**Evaluation Status:**
- **Live Offline Baseline Measured:** `/usr/bin/espeak-ng` (`hi`, `mr`, `en-gb`) synthesized real Hindi, Marathi, and English WAVs, verified via Energy VAD and round-trip `faster-whisper-small` intelligibility.
- **Neural Indic TTS Blocked Pending GPU / Credentials:** `bodhan-ai/indic-speak`, `maya-research/maya2-native`, and `ai4bharat/IndicF5` (gated on HF) require dedicated GPU hosting (~6.5–8 GB VRAM for 3B BF16 models) and/or `HF_TOKEN`.

---

## 1. Measured Offline TTS Baseline (`espeak-ng`, GPLv3)

*(Measured via `python -m benchmarks.run_stage2_1_live` on CPU; `0 GB` VRAM, `$0` API cost.)*

| ID | Language & Voice | Text | Synth Latency | WAV Duration & Size | Energy VAD Speech | Round-Trip Whisper Transcript | Round-Trip CER |
|---|---|---|---|---|---|---|---|
| `tts_hi` | `hi` | `"पंखा बंद कर दिया है।"` | **19.3 ms** | `1.649 s` (`72.7 KB`) | `True` | `"पंका बंद कर दियाख"` | `0.2000` |
| `tts_mr` | `mr` | `"हॉलमधले दिवे बंद केले."` | **14.6 ms** | `1.806 s` (`79.7 KB`) | `True` | `"extrapolate the view on scale"` | `1.3889` |
| `tts_en` | `en-gb` | `"All living room lights are now off."` | **21.0 ms** | `1.927 s` (`85.0 KB`) | `True` | `"All living room lights are off."` | `0.1071` |

### Empirical Limitations Observed
- **Prosody & Naturalness:** `espeak-ng` generates intelligible English (`0.1071` CER) and passable Hindi (`0.20` CER) in `< 21 ms`, but Marathi pronunciation was poorly intelligible (`1.39` round-trip CER) and the voice sounds robotic.
- **Licensing Note:** `espeak-ng` is **GPLv3** (invoked via subprocess CLI rather than linked into proprietary binaries) — suitable only as an optional local offline emergency fallback or chime indicator, **not** as Ziva's Alexa-grade primary voice.

---

## 2. Neural Indic TTS Candidate Comparison (VRAM, Streaming & Licensing)

| Model | Params | License / Gating | Streaming Support | Coverage | Est. VRAM | Status |
|---|---|---|---|---|---|---|
| **`maya-research/maya2-native`** | ~3B (BF16) | **Apache 2.0** | **Yes (real-time streaming TTS)** | 11+ Indian langs + English (incl. `hi`, `mr`) | ~6.5–8 GB (BF16) | **Blocked (GPU host / `HF_TOKEN`)** |
| **`bodhan-ai/indic-speak`** | ~3B | **Indic Open Model License v1.0** (free commercial self-hosting with attribution; third-party API resale restricted) | Non-streaming default | **22 Indian langs + English** + code-mixed speech | ~6.5–8 GB (BF16) | **Blocked (GPU host / `HF_TOKEN`)** |
| **`ai4bharat/IndicF5`** | ~0.4B | **Gated on Hugging Face** (requires terms acceptance) | Non-streaming | 11 Indian langs (`hi`, `mr`, etc.) | ~1.2–1.8 GB (FP16) | **Blocked (HF gated access + `HF_TOKEN`)** |

---

## 3. Reproducible Neural TTS Test Procedure

Once `HF_TOKEN` and a dedicated GPU node (or cloud inference endpoint) are provisioned:
1. Accept gated model terms if benchmarking `ai4bharat/IndicF5`.
2. Run identical Hindi (`"पंखा बंद कर दिया है।"`), Marathi (`"हॉलमधले दिवे बंद केले."`), English (`"All living room lights are now off."`), and Hinglish (`"Sure! AC temperature 24 degrees kar diya."`) prompts through `maya-research/maya2-native` and `bodhan-ai/indic-speak`.
3. Measure time-to-first-audio-chunk (`ms`), total generation time (`ms`), barge-in abort latency, and human listening MOS for code-mixed pronunciation.
