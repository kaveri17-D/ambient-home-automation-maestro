# Ziva AI Brain — Free-Tier Provider Setup Guide

Ziva Stage 5 prioritizes **free-tier AI providers** and refuses paid models by default (`AI_ALLOW_PAID_MODELS=false`).

---

## 1. Environment Variables Summary

| Variable | Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | `""` | Google AI Studio free-tier API key (`https://aistudio.google.com/apikey`) |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Primary Gemini model (free tier) |
| `GEMINI_ENABLED` | `true` | Enable/disable Gemini provider |
| `OPENROUTER_API_KEY` | `""` | OpenRouter API key (`https://openrouter.ai/keys`) |
| `OPENROUTER_MODEL` | `meta-llama/llama-3.3-70b-instruct:free` | Must end in `:free` when `AI_ALLOW_PAID_MODELS=false` |
| `OPENROUTER_ENABLED` | `false` | Enable OpenRouter secondary fallback |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Local dev Ollama host (never exposed publicly) |
| `OLLAMA_MODEL` | `qwen3:4b` | Local tool-capable model |
| `OLLAMA_ENABLED` | `false` | Enable for local offline development (ignored on Vercel) |
| `AI_PRIMARY_PROVIDER` | `gemini` | First provider attempted |
| `AI_FALLBACK_PROVIDER` | `openrouter` | Secondary provider if primary fails or hits quota |
| `AI_LOCAL_PROVIDER` | `ollama` | Local provider prior to deterministic fallback |
| `AI_ALLOW_PAID_MODELS` | `false` | Hard guardrail blocking paid models / HTTP 402 |
| `AI_DAILY_REQUEST_LIMIT` | `40` | Application-side daily remote LLM request cap (UTC rollover) |
| `AI_REQUEST_TIMEOUT_SECONDS` | `25` | Per-request timeout across external providers |

---

## 2. Setting Up Google Gemini (Primary)

1. Generate a free API key in Google AI Studio.
2. Add it cleanly (without quotes) to `backend/.env` locally or Vercel Production:
   ```bash
   cd /home/system/Desktop/AMBIENT
   printf '%s' 'YOUR_GEMINI_KEY' | vercel env add GEMINI_API_KEY production
   ```
3. Verify `GEMINI_MODEL=gemini-3.8-flash` and `GEMINI_ENABLED=true`.

> **Note:** Paid Gemini models (`pro`, `ultra`) are blocked automatically when `AI_ALLOW_PAID_MODELS=false`.

---

## 3. Setting Up OpenRouter (Secondary Free Fallback)

1. Create an API key on OpenRouter without purchasing credits.
2. Choose an explicitly free `:free` model such as `meta-llama/llama-3.3-70b-instruct:free`.
3. Configure:
   ```env
   OPENROUTER_ENABLED=true
   OPENROUTER_MODEL=meta-llama/llama-3.3-70b-instruct:free
   OPENROUTER_API_KEY=sk-or-v1-...
   ```
   OpenRouter HTTP `402` or any model ID missing `:free` is rejected immediately without billing.

---

## 4. Setting Up Local Ollama (Offline Development Only)

1. Install Ollama locally and pull the model:
   ```bash
   ollama pull qwen3:4b
   ```
2. Set in `backend/.env`:
   ```env
   OLLAMA_ENABLED=true
   OLLAMA_BASE_URL=http://localhost:11434
   OLLAMA_MODEL=qwen3:4b
   ```
3. Check health via `GET /api/v1/ai/providers/status` (authenticated). On Vercel serverless, Ollama automatically reports unavailable so requests never hang trying to reach `localhost`.

---

## 5. Voice Speech-to-Text (`HF_TOKEN`) Note

Microphone audio fallback recording (`MediaRecorder`) still uses Hugging Face Whisper (`openai/whisper-large-v3-turbo`) via `HF_TOKEN`. Ensure your Hugging Face token is fine-grained with **"Make calls to Inference Providers"** enabled (no quotes).
