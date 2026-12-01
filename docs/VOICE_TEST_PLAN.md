# Ziva (built on Ambient) — Voice Verification & Benchmark Test Plan (`VOICE_TEST_PLAN.md`)

**Status:** Stage 0 Planning Deliverable (No test implementation started)  
**Purpose:** Define objective quality targets, reproducible benchmark suites, and security/isolation test gates for Stages 1–8.

---

## 1. Quantitative Engineering Targets

*(Targets to validate during Stages 2–8; not claims about untested models.)*

| Metric | Target | Measurement Scope |
|---|---|---|
| Wake-word detection accuracy | `> 95%` | Custom `"Hey Ziva"` / `"अरे ज़ीवा"` / `"ए झिवा"` test clips (quiet + home ambient noise) |
| Hindi / Marathi command ASR recognition | `> 90%` | Curated 500–1,000 utterance home-domain evaluation set (native + Romanized + code-mixed) |
| Device tool-call accuracy | `> 98%` | Structured `{tool, device_id, state}` accuracy on valid commands |
| Language identification accuracy | `> 95%` | Tier 1 (`hi`, `mr`, `en`, Hinglish, Marathi-English) & Tier 2 test set |
| End-to-end short-command latency | `< 2.5s` | Speech-end (VAD) → tool execution → first TTS audio byte (with dedicated GPU inference) |
| Cross-user audio / event leakage | `0` | Automated concurrent multi-user WebSocket & API isolation tests |
| Safety-critical mis-execution | `0` | Invalid commands, unknown devices, unconfirmed lock/alarm mutations |

---

## 2. Evaluation Dataset Composition (Target: 500–1,000 Utterances)

Before any fine-tuning:
- **Public Baselines:** Stratified samples from `ai4bharat/Kathbath` (ASR), `ai4bharat/Svarah` (Indian-accented English), and `ai4bharat/IndicCMix` (code-mixing).
- **Home-Domain Curated Set:** Multi-speaker recordings & transcripts covering:
  - **Hindi:** `"अरे ज़ीवा, पंखा बंद कर"`, `"लिविंग रूम का एसी 24 डिग्री पर सेट कर दो"`, `"आज बारिश होने वाली है क्या?"`
  - **Marathi:** `"झिवा, हॉलमधले दिवे बंद कर"`, `"बेडरूमचा पंखा चालू कर"`, `"पाऊस पडतोय का?"`
  - **Code-Mixed (Hinglish & Marathi-English):** `"Ziva, light on kar do"`, `"Ziva, it's too hot. AC thoda kam kar do"`, `"Ziva, bedroom light on kar"` → `"Ab fan bhi chalu kar"`
  - **Romanized Inputs:** `"Pankha band kar"`, `"Light chalu kar"`, `"Jevan zala ka?"`, `"Paus padtoy ka?"`
  - **Acoustic Conditions:** Clean close-mic, TV/fan background noise, and far-field room speech.

---

## 3. Automated Test Matrix (Required Across Stages)

| Category | Test Coverage |
|---|---|
| **1. Audio & VAD** | PCM16/WebM chunk framing, Silero VAD speech start/end boundary detection, silence rejection, empty/corrupt audio error handling. |
| **2. Speech Recognition (ASR)** | Adapter contract tests with deterministic mock + real model smoke tests for Hindi, Marathi, Indian English, and code-switched phrases. |
| **3. Language & Dialect ID** | Accurate tagging of `hi-IN`, `mr-IN`, `en-IN`, `hi-en` (Hinglish), `mr-en` (Marathi-English), Roman script vs. Devanagari, and dialect hints. |
| **4. LLM & Tool Routing** | Structured JSON tool-call parsing, multi-turn room/device coreference (*"ab fan bhi"*), invalid/hallucinated `device_id` rejection, and offline deterministic parser fallback when cloud LLM is unreachable. |
| **5. Smart Home Execution** | Single-device, multi-device, scene, sensor query, and routine creation routing through `control_device` / `AutomationRule`; sensitive actions (`lock` unlock, `alarm` disarm) blocked until explicit confirmation. |
| **6. TTS Generation & Streaming** | Audio payload synthesis in Hindi, Marathi, and English; non-empty valid audio format; graceful text fallback if TTS inference service is unavailable. |
| **7. Wake-Word & Barge-In** | Local wake-word trigger state transitions (`STANDBY → LISTENING → PROCESSING → SPEAKING → STANDBY`), conversation timeout reset, and barge-in cancellation stopping active TTS stream immediately. |
| **8. Security & Multi-User Isolation** | Unauthenticated `/ws/voice` rejected (`1008`); concurrent User A and User B `/ws/voice` sessions prove zero cross-user transcripts, TTS audio, conversation memory, or device control; `store_audio_samples=False` ensures zero audio files written to disk by default. |
| **9. Resilience & Regression** | Network drop / ASR or LLM timeout triggers clean error recovery & local hybrid fallback; all existing `backend/tests/test_backend.py` (7/7) and `frontend` (`lint`, `tsc`, `build`) continue passing after every stage. |
