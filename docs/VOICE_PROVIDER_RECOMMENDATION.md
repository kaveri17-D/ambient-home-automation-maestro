# Ziva Stage 2.1 — Provider & Architecture Recommendation (`VOICE_PROVIDER_RECOMMENDATION.md`)

**Status:** Stage 2.1 Validated Local Findings + Documented Cloud/GPU Requirements  
**Hardware Reality:** Dell Precision `i7-8850H` (12 threads), `14 GiB` RAM, `NVIDIA Quadro P3200 6 GB VRAM`.

---

## 1. Verified vs. Provisional Conclusions After Stage 2.1

### What Is Now Empirically Proven (Stage 2.1)
1. **Language ID + Code-Switching + Normalization Works Locally at `< 1 ms`:**
   - Fixing the `"चालू"` ambiguity raised Stage 2 benchmark Language ID accuracy from `94.44%` to **`100.0%` (`18/18`)**, Code-Switching to **`100.0%`**, and deterministic device tool-call accuracy from **`35.71%` → `100.0%` (`14/14`)** in `0.204 ms` mean latency (`0` GPU VRAM).
2. **Generic `faster-whisper-small` (CPU `int8`) Is Proven Inadequate for Ziva:**
   - Evaluated on 9 real human-recorded Hindi, Marathi, and English WAV clips: achieved `100%` auto language ID on English (`CER 0.04`), **`33%` on Hindi (`CER 0.22`)**, and **`0%` on Marathi (`CER 1.86`, `47.8s` decoding stall on `mr_02`)** at `1,263.5 MB` peak RSS. Ziva **must** use Indian-tuned ASR (`Indic-Transcribe-Flex` or `IndicConformer-600M`).
3. **`espeak-ng` Is Proven Useful Only as an Offline Emergency Chime/Fallback:**
   - Synthesizes in `14.6–21.0 ms` (`0` VRAM, `$0` cost), intelligible in English (`0.107` round-trip CER) and rough Hindi (`0.20` CER), but poor in Marathi (`1.39` round-trip CER) and robotic. Production Ziva requires neural TTS (`Maya 2 Native` / `Indic-Speak`).

### What Remains Provisional Until API Keys / GPU Endpoints Are Supplied
- Live audio WER/CER of `IndicConformer-600M` vs `Indic-Transcribe-Flex` (blocked on `HF_TOKEN` HTTP `401` / `VOICE_ASR_ENDPOINT`).
- Live Hinglish tool-calling quality & latency of `Dhee-NxtGen-Qwen3-Indic 4B` vs `Qwen3-4B-Instruct` vs `Gemini 2.5 Flash` (blocked on `GEMINI_API_KEY` / `HF_TOKEN`).
- Live streaming audio MOS & first-byte latency of `Maya 2 Native` vs `Indic-Speak` (blocked on `HF_TOKEN` / dedicated GPU host).

---

## 2. Recommended Practical Stack & Costs

| Layer | Recommended Choice | Fallback | Hosting | Cost & License Considerations |
|---|---|---|---|---|
| **Audio + Wake-Word (`"Hey Ziva"`)** | Custom `"Hey Ziva"` via `openWakeWord` framework | Push-to-talk mic | Local CPU (`0` VRAM) | Apache 2.0 code; must train custom weights (avoid CC BY-NC-SA 4.0 English defaults) |
| **VAD** | **Silero VAD** (`onnxruntime` CPU) | `EnergyVADAdapter` (Stage 1) | Local CPU (`0` VRAM) | **MIT License** (`$0`) |
| **ASR** | **`bodhan-ai/indic-transcribe-flex`** (self-hosted) or **`indic-conformer-600m-multilingual`** (MIT) | `hybrid_text_hint` / browser Web Speech | Dedicated GPU (`1× T4/L4`) | Indic-Transcribe: *Indic Open Model License v1.0* (self-host OK w/ attribution, no third-party ASR API resale); IndicConformer: **MIT** |
| **Normalizer & Rule Router** | **Ziva Stage 1 Normalizer + Deterministic Tool Parser** | — | Local FastAPI CPU | `$0`, `< 1 ms`, 100% offline critical commands |
| **Multilingual LLM** | **`Qwen3-4B-Instruct-2507`** vs **`Dhee-Qwen3-Indic 4B`** (benchmark both on Hinglish) | **Gemini 2.5 Flash/Pro** (`GEMINI_API_KEY`) | Dedicated GPU / Cloud API | Both 4B models: **Apache 2.0**; Gemini: pay-per-token API |
| **TTS** | **`maya-research/maya2-native`** (streaming) | **`bodhan-ai/indic-speak`** / offline `espeak-ng` chime | Dedicated GPU | Maya 2: **Apache 2.0**; Indic-Speak: *Indic Open Model License v1.0* |

---

## 3. Required Credentials to Complete Live Cloud Validation

Before or during **Stage 3**, provide whichever keys you wish to benchmark in `backend/.env` (never commit):
1. `GEMINI_API_KEY` — Enables live Gemini 2.5 Flash/Pro multilingual conversational benchmarks in `benchmarks/run_stage2_1_live.py` and `maestro_graph.py`.
2. `HF_TOKEN` — Unlocks Hugging Face Router inference (`401` without it) and gated Indic datasets/models (`ai4bharat/Kathbath`, `ai4bharat/Svarah`, `ai4bharat/IndicF5`).
3. `VOICE_ASR_ENDPOINT` (optional self-hosted GPU URL) — Enables `HTTPInferenceASRAdapter` live WER testing against `IndicConformer` / `Indic-Transcribe`.
