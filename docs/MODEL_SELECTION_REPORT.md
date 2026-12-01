# Ziva (built on Ambient) — Model Selection & Benchmarking Report (`MODEL_SELECTION_REPORT.md`)

**Status:** Stage 0 Evaluation Matrix (No benchmarks executed yet; adapter architecture planned for Stage 1–2)  
**Hardware Reality:** Development laptop GPU is a Dell Precision Quadro P3200 (**6 GB VRAM**). Simultaneous local hosting of ASR + 4B LLM + 3B TTS exceeds 6 GB VRAM; therefore, benchmark evaluation will separate local edge components (wake-word + Silero VAD + rule parser) from dedicated GPU/cloud inference services.

---

## 1. Main Multilingual LLM Candidates (Ziva Brain)

| Model | Parameters | License | Language Coverage | Key Strengths | Known Risks / Caveats | Planned Benchmark Role |
|---|---|---|---|---|---|---|
| **`dheeyantra/dhee-nxtgen-qwen3-indic`** | 4B (Qwen3 base) | Apache 2.0 | 14 Indian languages (incl. Hindi, Marathi, Bengali, Tamil, Telugu, Gujarati, Kannada, Malayalam, Odia, Punjabi, Assamese, Maithili, Sanskrit, Sindhi) | Designed for Indic assistant chat & function-calling workflows; compact enough for single-GPU quantized cloud/dedicated serving | Model card warns heavy code-mixing can degrade output quality; native-script focused vs. Romanized Hinglish | **Primary Indic LLM candidate** |
| **Qwen3 Instruct (4B / 8B)** (`Qwen`) | 4B / 8B | Apache 2.0 (check specific variant) | Broad multilingual incl. English & major Indian languages | Strong instruction following, JSON tool calling, code-mixing robustness | May have weaker colloquial Marathi/regional nuance than Indic-tuned models | **Primary comparison baseline** |
| **Existing Gemini 2.5 Pro / Flash** (`backend/app/agents/maestro_graph.py`) | Cloud API | Proprietary | Broad Indic + English + code-mixing | Already integrated via `langchain-google-genai`; zero local VRAM needed | Requires external `GEMINI_API_KEY` & internet connectivity | **Optional cloud fallback & quality ceiling reference** |
| **Deterministic Rule / Lexicon Parser** (`maestro_graph.py` extension) | N/A (CPU) | Project code | English + Hindi + Marathi smart-home lexicon | Sub-10ms latency, zero hallucination, works 100% offline | Limited to structured smart-home commands & scenes | **Safety-critical & offline local fallback** |

### LLM Evaluation Criteria (Stage 2)
- Tool-call JSON validity & schema adherence (`>= 98%` target)
- Hinglish & Marathi-English code-mixing comprehension (both Devanagari and Romanized)
- Multi-turn coreference accuracy (*"Bedroom light on kar"* → *"Ab fan bhi chalu kar"*)
- Hallucination rate on non-existent devices/rooms (`0%` allowed to execute)
- Time-to-first-token & full response latency

---

## 2. Automatic Speech Recognition (ASR) Candidates

| Model | Parameters | License | Coverage | Architecture / Notes |
|---|---|---|---|---|
| **`ai4bharat/indic-conformer-600m-multilingual`** | 600M | MIT | 22 official Indian languages | Hybrid CTC + RNNT Conformer; permissive MIT license; model card points to Indic-Transcribe as a newer alternative |
| **AI4Bharat IndicTranscribe** (`ai4bharat.iitm.ac.in`) | Pending release check | Verify per release | Indian languages + accented/code-mixed speech | Recommended by IndicConformer card as newer, higher-accuracy option; must verify exact checkpoint, API, and license in Stage 2 |

### ASR Evaluation Criteria (Stage 2)
- Word Error Rate (WER) & Character Error Rate (CER) on Hindi, Marathi, Indian English (`Svarah`), and code-mixed utterances (`IndicCMix` + internal smart-home utterances)
- Handling of Romanized vs. Devanagari transcription of English appliance nouns (`"AC"`, `"light"`, `"fan"`, `"living room"`)
- Inference latency on short 2–5 second home commands + streaming partial transcript capability

---

## 3. Text-to-Speech (TTS) Candidates

| Model | Approx. Size | License / Access | Coverage | Streaming & Voice Features | Stage 2 Evaluation Order |
|---|---|---|---|---|---|
| **`bodhan-ai/indic-speak`** | ~3B | Verify exact repo license in Stage 2 | 22 Indian languages + English | General-purpose Indic TTS; targets code-mixed speech pronunciation | **#1 First TTS candidate** |
| **`maya-research/maya2-native`** | ~3B (BF16) | Apache 2.0 | 11+ Indian languages + English (incl. Hindi, Marathi, Bengali, Gujarati, Kannada, Malayalam, Assamese, etc.) | Designed for **real-time streaming TTS** and voice agents; zero-shot voice cloning | **#2 Streaming TTS candidate** |
| **`ai4bharat/IndicF5`** | ~0.4B | **Gated** on Hugging Face (requires terms acceptance) | 11 Indian languages (Assamese, Bengali, Gujarati, Hindi, Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil, Telugu) | Lightweight footprint (0.4B), trained on 1,400+ hours (`IndicVoices-R`, `Rasa`, `IndicTTS`, `LIMMITS`) | **#3 Lightweight comparison candidate** |

### TTS Evaluation Criteria (Stage 2)
- Same-sentence A/B listening evaluation across Hindi, Marathi, and Hinglish/Marathi-English code-mixed replies (e.g., *"Sure! AC temperature 24 degrees kar diya."*)
- Time-to-first-audio-byte (streaming latency) and barge-in cancellation responsiveness
- Pronunciation accuracy for numbers, temperatures (`24°C`), and English appliance names inside Indian sentences

---

## 4. Local Edge Audio Components (Wake-Word & VAD)

| Component | Candidate | License | Notes & Engineering Constraints |
|---|---|---|---|
| **Voice Activity Detection (VAD)** | **Silero VAD** (`snakers4/silero-vad`) | **MIT** (code & weights) | Lightweight CPU execution, low latency, permissive license out of the box; determines end-of-speech pause and barge-in speech onset. |
| **Wake-Word Detection** (`"Hey Ziva"`) | **openWakeWord** (`dscripka/openWakeWord`) | Code: **Apache 2.0**; default pre-trained models: **CC BY-NC-SA 4.0** | Pre-trained models are English-only and non-commercial. Must train & validate a custom multilingual wake-word model (`"Hey Ziva"`, `"अरे ज़ीवा"`, `"ए झिवा"`) on permissive/recorded audio in Stage 5. |

---

## 5. Final Selection Governance

No model will be locked into production from model-card claims alone. Every candidate plugs into an adapter (`ASRAdapter`, `LLMAdapter`, `TTSAdapter`, `WakeWordAdapter`) and must pass the reproducible evaluation harness defined in `docs/VOICE_TEST_PLAN.md` before promotion.
