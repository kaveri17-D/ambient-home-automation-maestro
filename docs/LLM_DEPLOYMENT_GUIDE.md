# Ziva LLM Deployment Guide

## 1. Local Workstation (Ollama + Quadro P3200 6 GB)
```env
OLLAMA_ENABLED=true
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen3:4b-instruct
OLLAMA_NUM_CTX=8192
AI_PRIMARY_PROVIDER=ollama
AI_LOCAL_ONLY=true   # or false with AI_ALLOW_CLOUD_FALLBACK=true
AI_ALLOW_PAID_MODELS=false
```

## 2. Cloud Control Plane (Vercel Preview / Serverless)
- Local Ollama is automatically disabled when `VERCEL=1`.
- Uses `GEMINI_ENABLED=true`, `GEMINI_MODEL=gemini-3.5-flash-lite`, `AI_PRIMARY_PROVIDER=gemini`, `AI_ALLOW_PAID_MODELS=false`, and `DeterministicProvider` failover.
