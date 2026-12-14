# Stage 5 — Release Readiness Report

- **Backend:** `.venv/bin/ruff check .` (`0` errors); `PYTHONPATH=. .venv/bin/pytest -v` (**85 passed, 3 skipped**).
- **Frontend:** `npm run lint`, `npx tsc --noEmit`, `npm run build` (**16/16** static routes).
- **Database Migrations:** Alembic head `a1b2c3d4e5f6` applied to Neon staging PostgreSQL and verified reversible on SQLite.
- **Preview Deployment:** `https://ambient-home-automation-maestro-git-main-kaveri-d.vercel.app` (Production untouched).
- **Known Gaps:**
  - Single-turn live LLM tool accuracy: `qwen3:4b-instruct` = `76.7%` (`23/30`), `gemini-3.5-flash-lite` = `86.7%` (`26/30`).
  - Marathi ASR (`faster-whisper-small` / `gemini-asr`): phonetic drift on synthetic Marathi audio.
  - Physical hardware & Google OAuth live credentials pending.
