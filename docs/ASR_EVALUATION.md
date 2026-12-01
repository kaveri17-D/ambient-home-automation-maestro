# Ziva Stage 2.1 — ASR Evaluation (`ASR_EVALUATION.md`)

**Evaluation Status:**
- **Live Human Speech Tested:** `faster-whisper-small` (`int8` CPU, MIT license) evaluated on **9 real human-recorded CC-BY-SA WAV clips** (3 Hindi, 3 Marathi, 3 English from Wikimedia Commons Lingua Libre).
- **Blocked Pending Credentials / GPU Hosting:** `ai4bharat/indic-conformer-600m-multilingual` and `bodhan-ai/indic-transcribe-flex` (probing HF Router returned **HTTP `401`** due to missing `HF_TOKEN`; `VOICE_ASR_ENDPOINT` is unset).

---

## 1. Measured Human Speech ASR Results (`faster-whisper-small`, CPU `int8`)

*(Measured via `python -m benchmarks.run_stage2_1_live`; model load time `1,411.4 ms`, peak process RSS `1,263.5 MB`.)*

| Sample ID | Expected Lang | Human Reference | Auto-Detected Lang (Prob) | Auto Transcript | Hinted Transcript (`language=lang`) | Hinted WER | Hinted CER | Hinted Latency |
|---|---|---|---|---|---|---|---|---|
| `hi_01` | `hi` | `वर्षा` | `en` (`0.472`) | `Bursa` | `बर्शा` | `1.00` | `0.40` | `1,962.1 ms` |
| `hi_02` | `hi` | `बनाना` | `hi` (`0.623`) | `बनाना` | `बनाना` | **`0.00`** | **`0.00`** | `2,140.8 ms` |
| `hi_03` | `hi` | `सोलह` | `ur` (`0.625`) | `سولہ` | `सोला` | `1.00` | `0.25` | `1,740.8 ms` |
| `mr_01` | `mr` | `पाणीपुरी` | `es` (`0.422`) | `y ya que son los prietes...` | `तुव्यागे सब से लोग...` | `7.00` | `3.875` | `2,543.6 ms` |
| `mr_02` | `mr` | `पाटवडी` | `en` (`0.272`) | *(empty)* | *(empty)* | `1.00` | `1.00` | **`47,809.2 ms`** |
| `mr_03` | `mr` | `वैद्य लावगण` | `en` (`0.446`) | `We're good logo` | `वे दिला उगरना` | `1.50` | `0.70` | `9,274.9 ms` |
| `en_01` | `en` | `illumine` | `en` (`0.641`) | `Illumin.` | `Illumin.` | `1.00` | `0.125` | `1,812.8 ms` |
| `en_02` | `en` | `defiant` | `en` (`0.956`) | `Defiant.` | `Defiant.` | **`0.00`** | **`0.00`** | `1,765.6 ms` |
| `en_03` | `en` | `preventative` | `en` (`0.988`) | `preventative.` | `preventative.` | **`0.00`** | **`0.00`** | `1,764.7 ms` |

### Key Empirical Findings
1. **Why Whisper `small` Is Unusable for Ziva's Marathi & Hinglish Home Control:** Even with explicit `language="mr"`, `faster-whisper-small` hallucinated multi-word nonsense on `"पाणीपुरी"`, emitted empty output after `47.8s` on `"पाटवडी"`, and misidentified `2/3` short Hindi clips as English and Urdu.
2. **CPU Latency & Memory:** Even a 244M `int8` model consumed `1,263.5 MB` peak RSS and `1.7–2.1s` per 1-second clip on CPU (up to `47.8s` on Marathi decoding loops), failing the `< 2.5s` end-to-end target.
3. **Romanized Hindi/Marathi Audio Note:** ASR outputs depend on checkpoint training script (`-core` emits Devanagari; `-flex` emits mixed/Romanized). Stage 1's text normalizer handles Romanized inputs when supplied via hybrid browser Web Speech or `-flex` transcripts.

---

## 2. IndicConformer vs. Indic-Transcribe (Verified Specs, Costs & Licensing)

| Attribute | `ai4bharat/indic-conformer-600m-multilingual` | `bodhan-ai/indic-transcribe-core` / `-flex` |
|---|---|---|
| **Parameters** | 600M (CTC + RNNT) | ~1B (FastConformer + Transformer) |
| **Coverage** | 22 Indian languages | 25 (`-core`) / 27 (`-flex`, incl. mixed & Romanized) |
| **Live Test Status** | **Blocked (HTTP 401 — missing `HF_TOKEN`)** | **Blocked (no `VOICE_ASR_ENDPOINT` / `HF_TOKEN`)** |
| **License & Commercial Risk** | **MIT License** — zero commercial resale/API restrictions | **Indic Open Model License v1.0** — self-hosted product use permitted with attribution; **commercial third-party hosted ASR API access restricted without written permission** |
| **Hosting Cost Estimate** | Self-hosted on 1× T4/L4 GPU (`~2 GB` VRAM) or ONNX | Self-hosted on 1× T4/L4 GPU (`~3–4 GB` VRAM); cannot co-host with 4B LLM + 3B TTS on 6 GB P3200 |

---

## 3. Reproducible Live IndicConformer / Indic-Transcribe Test Procedure

Once `HF_TOKEN` (with gated access accepted if applicable) or a dedicated GPU `VOICE_ASR_ENDPOINT` is configured:
```bash
export HF_TOKEN="<your_huggingface_token>"
# Or point Stage 1 HTTPInferenceASRAdapter to your dedicated GPU server:
export VOICE_ASR_PROVIDER="indic_conformer_http"
export VOICE_ASR_ENDPOINT="http://<gpu-host>:8080/transcribe"

cd backend
PYTHONPATH=. .venv/bin/python -m benchmarks.run_stage2_1_live
```
