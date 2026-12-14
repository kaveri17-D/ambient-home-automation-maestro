# Stage 2 — Voice & Persistent Memory Certification Report

- **English (`en-IN`):** `piper_onnx` TTS `480 ms`; `FasterWhisper-small` `'Turn on the bedroom light.'` (`3,214 ms`); `Gemini-ASR` `'Turn on the bedroom light.'` (`3,430 ms`).
- **Hindi (`hi-IN`):** `piper_onnx` TTS `400 ms`; `FasterWhisper-small` `'बे दूम का पंखा चालू करो'` (`2,205 ms`); `Gemini-ASR` `'Bedroom ka pankha chalu karo.'` (`1,743 ms`).
- **Marathi (`mr-IN`):** `mms_tts_mar` TTS `5,352 ms` (cold load); `FasterWhisper-small` `'रादा लाईद बन्द का'` (`2,112 ms`); `Gemini-ASR` `'Hello Madra light band kar.'` (`5,642 ms`). Marathi ASR remains **PARTIAL** due to phonetic drift on both engines.
- **Memory & Safety:** Cross-session persistence, user/household isolation, secret scrubbing, and prompt-injection sanitization verified via `test_ziva_completion.py`, `test_llm_certification.py`, and `test_cross_stage_e2e.py`.
