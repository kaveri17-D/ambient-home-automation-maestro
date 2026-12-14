# Ziva Stage 7 — ASR Evaluation (`ASR_EVALUATION.md`)

**Evaluation Date:** 2026-12-14  
**Workstation Hardware:** Intel Core i7-8850H CPU, 14 GiB RAM, NVIDIA Quadro P3200 Mobile (6 GB VRAM, `sm_61` — reserved for `qwen3:4b-instruct` via Ollama; `ctranslate2` on CUDA failed due to missing `libcublas.so.12`, so local ASR runs on CPU `int8` with `0 MB` VRAM).

---

## 1. Local Open-Source ASR Smoke Test Results (CPU `int8`)

Measured on real human Wikimedia Commons Lingua Libre WAV clips (`en_02`, `hi_02`, `mr_01`) and local neural-TTS smart-home commands (`en`, `hi`, `mr`) using `vad_filter=True` and `condition_on_previous_text=False`:

| Model | Load Time | Peak RSS | `en_02` (`defiant`) | `hi_02` (`बनाना`) | `mr_01` (`पाणीपुरी`) | Smart-Home `en` | Smart-Home `hi` | Smart-Home `mr` (`हॉलमधले दिवे बंद कर.`) |
|---|---|---|---|---|---|---|---|---|
| **`faster-whisper-small`** | `949.0 ms` | `1,810.4 MB` | `Defiant.` (**WER 0.0**, `1.82 s`) | `बनाना` (**WER 0.0**, `1.87 s`) | Hallucinated (`WER 7.0`, `2.73 s`) | `Turn on the living room light.` (**WER 0.0**, `1.87 s`) | `लिविन्द रुम की बत्ती चालूकर दो` (`CER 0.167`, `2.35 s`) | `language="mr"` stalled `47.07 s`; **`language="hi"` fallback:** `रल्मद लेदिवे बन्द कर` (`2.44 s`) |
| **`faster-whisper-medium`** | `3,154.2 ms` | `3,703.7 MB` | `Defiant.` (**WER 0.0**, `5.08 s`) | `बनाना` (**WER 0.0**, `5.10 s`) | `‡ ‡ ‡ ‡` (`136.3 s` loop) | `Turn on the living room light.` (**WER 0.0**, `5.32 s`) | `लिविंड रूम की बत्ती चालू कर दो` (`CER 0.042`, `6.57 s`) | `HANMAD LE kidnapp.` (`124.9 s` loop) |
| **`deepdml/faster-whisper-large-v3-turbo-ct2`** | `3,019.8 ms` | `3,584.2 MB` | `Defiant.` (`8.89 s`) | `बनाना` (`9.05 s`) | Hallucinated (`9.46 s`) | — | — | **`हलुमद ले दिवे बंद कर।`** (`9.21 s`) |

### Key Empirical Findings
1. **Whisper-Small Marathi Loop Bug Fixed:** Passing `language="mr"` to `faster-whisper-small` triggers a 46–47 s repetition loop. Mapping `mr` → `hi` (Whisper's shared Devanagari head) when `VOICE_WHISPER_MODEL=small` drops latency from `47.07 s` to `2.44 s` while keeping `1,810 MB` RSS.
2. **Selected Local ASR:** `FasterWhisperLocalASRAdapter` (`VOICE_ASR_PROVIDER=faster_whisper_local`, configurable `VOICE_WHISPER_MODEL=small` default for `< 2.5 s` EN/HI, or `deepdml/faster-whisper-large-v3-turbo-ct2` when higher Marathi Devanagari accuracy is prioritized over `~9 s` CPU latency).
3. **Gated Indic Models:** `ai4bharat/indic-conformer-600m-multilingual` and `ai4bharat/indicwav2vec-*` are `gated=auto` on Hugging Face (blocked without `HF_TOKEN` + gated access approval) and remain supported via `HTTPInferenceASRAdapter` (`VOICE_ASR_PROVIDER=indic_conformer_http` or `huggingface_router`).
4. **Cloud / Vercel Fallback:** On Vercel Serverless (`VERCEL=1`), local `faster-whisper` is disabled to stay under the 500 MB Python bundle limit; Ziva uses browser Web Speech (`SpeechRecognition`) or `HF_TOKEN` via `huggingface_router`.
