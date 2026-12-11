# Ziva Stage 6 — Indian-Language Voice Pipeline Validation & Architecture

**Last Validated:** 2026-12-11 (Live Workstation Audio + E2E Pipeline Run)  
**Raw Measured Evidence:** [stage6_voice_pipeline_results.json](file:///home/system/Desktop/AMBIENT/backend/benchmarks/stage6_voice_pipeline_results.json), [stage2_1_live_results.json](file:///home/system/Desktop/AMBIENT/backend/benchmarks/stage2_1_live_results.json)  
**Validation Runner:** [validate_voice_pipeline.py](file:///home/system/Desktop/AMBIENT/backend/benchmarks/validate_voice_pipeline.py)

---

## 1. End-to-End Modular Target Architecture

```text
Microphone (Web Speech API / MediaRecorder / Local Audio) — user-initiated only, barge-in stops TTS playback
    │
    ▼
Local Energy / Silero VAD (0 audio retention by default: VOICE_STORE_AUDIO_DEFAULT=false, audio_retained=false)
    │
    ▼
ASR Stage (`backend/app/voice/speech_recognition/asr_adapter.py`):
  ├── Offline Workstation Adapter: `FasterWhisperLocalASRAdapter` (lazy CPU int8; zero Vercel bundle bloat)
  ├── Online/Hybrid Cloud: Browser Web Speech API + HF Router Whisper (`HF_TOKEN`)
  └── Indic Production Target: `indic_conformer_http` (`ai4bharat/IndicConformerASR` HTTP microservice)
    │
    ▼
Language ID & Code-Switch Normalizer (`backend/app/voice/language_detection/detector.py`)
  (Measured 100.0% across 7/7 Stage 2.1 EN/HI/MR/Hinglish/Marathi-English NLU test prompts)
    │
    ▼
ConversationEngine -> Local `qwen3:4b-instruct` (Ollama) / Optional Gemini -> 8 LangGraph Agents -> 31 Validated Tools
    │
    ▼
TTS Stage (`backend/app/voice/text_to_speech/tts_adapter.py`):
  ├── Browser `window.speechSynthesis` (client EN/HI/MR fallback with barge-in cancellation)
  ├── Local Offline Binary: `EspeakLocalTTSAdapter` (`/usr/bin/espeak-ng`, GPLv3 subprocess, 0 VRAM)
  └── Neural Indic Target: `HTTPTTSAdapter` (`ai4bharat/IndicF5` / `indic-parler-tts` / `maya2-native`)
```

---

## 2. Live Measured Workstation Results (Workstream 4)

### 2.1 ASR Measurement (`FasterWhisperLocalASRAdapter` — `faster-whisper-small`, CPU `int8`, `1,437.5 MB` Peak RSS)

| Sample ID | Language | Reference | Measured Transcript | Latency | WER | CER | Honest Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `en_02` | `en-IN` | `"defiant"` | `"Defiant."` | `1,977.1 ms` | `0.00` | `0.00` | **PASS** (clean English) |
| `en_03` | `en-IN` | `"preventative"` | `"preventative."` | `2,048.1 ms` | `0.00` | `0.00` | **PASS** (clean English) |
| `cmd_en` | `en-IN` | `"Turn on living room light"` | `"Turn on living room light."` | `2,068.1 ms` | `0.00` | `0.00` | **PASS** (smart-home command) |
| `hi_01` | `hi-IN` | `"वर्षा"` | `"बर्शा"` | `4,849.4 ms` | `1.00` | `0.40` | **PARTIAL** (phonetic drift) |
| `hi_02` | `hi-IN` | `"बनाना"` | `"बनाना"` | `2,219.9 ms` | `0.00` | `0.00` | **PASS** |
| `mr_01` | `mr-IN` | `"पाणीपुरी"` | `"तुव्यागे सब से लोग पुर्ये ब्रेद्धाण मुदिं"` | `3,355.2 ms` | `7.00` | `3.88` | **FAIL (Whisper limitation)** |
| `mr_03` | `mr-IN` | `"वैद्य लावगण"` | `"वे दिला उगरना"` | `25,818.2 ms` | `1.50` | `0.70` | **FAIL (slow + inaccurate)** |

*Also previously measured in [ASR_EVALUATION.md](file:///home/system/Desktop/AMBIENT/docs/ASR_EVALUATION.md): `mr_02` (`"पाटवडी"`) stalled `47,809.2 ms` with empty output on Whisper `small`.*

- **Live Neural IndicConformer Status:** **`NOT_TESTED` / `BLOCKED_USER_ACTION`** — `HF_TOKEN` and `VOICE_ASR_ENDPOINT` are unset, and `torch` is intentionally excluded from `requirements.txt` for Vercel compliance. `indic_conformer_http` adapter routing is implemented and unit-tested (`test_voice_asr_adapters_routing_and_missing_pkg_fallback`).

### 2.2 TTS Measurement (`EspeakLocalTTSAdapter` — `/usr/bin/espeak-ng`, `0` VRAM)

| Sample ID | Language | Input Text | Latency | WAV Duration / Bytes | EnergyVAD Detected | Quality Notes |
| --- | --- | --- | --- | --- | --- | --- |
| `tts_en` | `en-IN` | `"Living room light is now on."` | `71.1 ms` | `1.679 s` / `74,108 B` | `True` | Intelligible (`0.11` prior round-trip CER); robotic formant |
| `tts_hi` | `hi-IN` | `"पंखा बंद कर दिया है।"` | `14.6 ms` | `1.649 s` / `72,748 B` | `True` | Passable (`0.20` prior round-trip CER); robotic formant |
| `tts_mr` | `mr-IN` | `"हॉलमधले दिवे बंद केले."` | `22.5 ms` | `1.806 s` / `79,708 B` | `True` | **Poor Marathi intelligibility** (`1.39` prior round-trip CER) |

- **Live Neural Indic TTS (`IndicF5` / `indic-parler-tts` / `maya2-native`) Status:** **`NOT_TESTED`** — no neural TTS weights downloaded (`6 GB` Quadro P3200 holds `3.83 GB` for `qwen3:4b-instruct`, leaving `~2.3 GB` VRAM, insufficient for simultaneous `3B` `maya2-native`/`indic-speak` BF16).

### 2.3 Full Offline End-to-End Voice Integration Test (`POST /api/v1/voice/chat`)

Executed live in [validate_voice_pipeline.py](file:///home/system/Desktop/AMBIENT/backend/benchmarks/validate_voice_pipeline.py) with **real WAV audio input (`audio_base64` only, zero `text_hint`)**:
- `Audio (WAV)` -> `EnergyVADAdapter` -> `FasterWhisperLocalASRAdapter` (`"Turn on living room light."`) -> `ConversationEngine` (`ollama:qwen3:4b-instruct`) -> `ToolExecutor` (`control_device`) -> SQLite `Living Ambient Light` mutated `False -> True` -> `EspeakLocalTTSAdapter` WAV audio reply generated -> **`audio_retained: false`** (`HTTP 200`, `31.63 s` cold ASR + LLM + TTS total).
- **Frontend Voice Safety & UX (`ziva-speech-panel.tsx` & `voice-capture.ts`):**
  - Explicit `getUserMedia` user-click trigger only (zero passive streaming).
  - Barge-in cancellation stops active `<audio>` elements (`activeAudioRef`) and `window.speechSynthesis` on mic click.
  - Text composer fallback + detailed permission/capture errors (`not-allowed`, `NotFoundError`, `network`, `no-speech`).
