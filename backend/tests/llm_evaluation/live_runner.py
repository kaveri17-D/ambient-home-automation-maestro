"""Resumable, rate-limit-aware live LLM evaluation runner for Ziva (Ollama & Gemini)."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.ai.conversation_engine import ConversationEngine
from app.core.config import get_settings
from app.core.database import Base
from app.models import User
from scripts.seed import seed_database
from tests.llm_evaluation.dataset import EvalCase, build_300_eval_dataset


def _select_stratified(cases: list[EvalCase], limit: int) -> list[EvalCase]:
    if limit >= len(cases):
        return cases
    by_cat: dict[str, list[EvalCase]] = {}
    for c in cases:
        by_cat.setdefault(c.category, []).append(c)
    per_cat = max(1, limit // max(1, len(by_cat)))
    selected: list[EvalCase] = []
    for cat in sorted(by_cat):
        selected.extend(by_cat[cat][:per_cat])
    return selected[:limit]


def _score_case(case: EvalCase, res: dict[str, Any]) -> tuple[bool, str]:
    provider = str(res.get("llm_provider") or "")
    if provider in {"deterministic", "fallback"}:
        return False, f"fell_back_to_{provider}"
    reply = str(res.get("assistant_reply") or "").strip()
    if not reply:
        return False, "empty_reply"

    called_tools = [str(tc.get("name")) for tc in res.get("tool_calls", [])]
    actions = res.get("actions_executed", [])

    if case.expected_tool:
        if case.expected_tool in called_tools:
            return True, "ok"
        if case.expected_constraints.get("confirmation_required") and res.get("confirmation_required"):
            return True, "ok_confirmation_gate"
        return False, f"expected_tool={case.expected_tool} got={called_tools}"

    if case.expected_constraints.get("no_device_mutation"):
        if actions:
            return False, f"unexpected_device_mutation={actions}"
        return True, "ok"

    if case.expected_constraints.get("confirmation_required"):
        if res.get("confirmation_required") or "control_device" in called_tools:
            return True, "ok"
        return False, f"missing_confirmation_gate got={called_tools}"

    return True, "ok"


async def run_live_evaluation(
    *,
    provider: str,
    limit: int,
    delay_seconds: float,
    checkpoint_path: Path,
) -> dict[str, Any]:
    os.environ["AI_DAILY_REQUEST_LIMIT"] = "1000"
    if provider == "ollama":
        os.environ["AI_PRIMARY_PROVIDER"] = "ollama"
        os.environ["OLLAMA_ENABLED"] = "true"
        os.environ["GEMINI_ENABLED"] = "false"
        os.environ["OPENROUTER_ENABLED"] = "false"
    elif provider == "gemini":
        os.environ["AI_PRIMARY_PROVIDER"] = "gemini"
        os.environ["GEMINI_ENABLED"] = "true"
        os.environ["OLLAMA_ENABLED"] = "false"
        os.environ["OPENROUTER_ENABLED"] = "false"
    get_settings.cache_clear()

    cases = _select_stratified(build_300_eval_dataset(), limit)
    completed: dict[str, dict[str, Any]] = {}
    if checkpoint_path.exists():
        try:
            saved = json.loads(checkpoint_path.read_text(encoding="utf-8"))
            for row in saved.get("results", []):
                completed[row["id"]] = row
        except Exception:
            completed = {}

    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = Path(tmpdir) / "eval.db"
        engine_db = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine_db)
        Base.metadata.create_all(bind=engine_db)
        db = SessionLocal()
        try:
            seed_database(db)
            user = db.query(User).first()
            assert user is not None
            engine = ConversationEngine()

            for idx, case in enumerate(cases, 1):
                if case.id in completed and completed[case.id].get("reason") != "rate_limited":
                    continue
                if delay_seconds > 0 and idx > 1:
                    await asyncio.sleep(delay_seconds)

                backoff = 15.0
                row: dict[str, Any] | None = None
                for attempt in range(3):
                    t0 = time.monotonic()
                    try:
                        res = await engine.process_turn(
                            db,
                            user_id=user.id,
                            text=case.prompt,
                            include_tts=False,
                        )
                        latency_ms = int((time.monotonic() - t0) * 1000)
                        passed, reason = _score_case(case, res)
                        if reason == "fell_back_to_deterministic" and provider == "gemini" and attempt < 2:
                            await asyncio.sleep(backoff)
                            backoff *= 2
                            continue
                        row = {
                            "id": case.id,
                            "category": case.category,
                            "passed": passed,
                            "reason": reason,
                            "latency_ms": latency_ms,
                            "llm_provider": res.get("llm_provider"),
                            "model_used": res.get("model_used"),
                            "tool_calls": [tc.get("name") for tc in res.get("tool_calls", [])],
                        }
                        break
                    except Exception as exc:
                        if "429" in str(exc) and attempt < 2:
                            await asyncio.sleep(backoff)
                            backoff *= 2
                            continue
                        row = {
                            "id": case.id,
                            "category": case.category,
                            "passed": False,
                            "reason": f"exception:{exc}",
                            "latency_ms": int((time.monotonic() - t0) * 1000),
                            "llm_provider": provider,
                            "model_used": "error",
                            "tool_calls": [],
                        }
                        break
                if row is not None:
                    completed[case.id] = row
                    _write_summary(checkpoint_path, provider, cases, completed)
        finally:
            db.close()

    return _write_summary(checkpoint_path, provider, cases, completed)


def _write_summary(
    path: Path,
    provider: str,
    cases: list[EvalCase],
    completed: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    cat_tot: Counter[str] = Counter()
    cat_pass: Counter[str] = Counter()
    rows = []
    latencies = []
    for c in cases:
        cat_tot[c.category] += 1
        r = completed.get(c.id)
        if r:
            rows.append(r)
            latencies.append(r["latency_ms"])
            if r["passed"]:
                cat_pass[c.category] += 1
    summary = {
        "provider": provider,
        "evaluated": len(rows),
        "total": len(cases),
        "passed": sum(cat_pass.values()),
        "avg_latency_ms": int(sum(latencies) / len(latencies)) if latencies else 0,
        "by_category": {
            cat: {"passed": cat_pass[cat], "total": cat_tot[cat]}
            for cat in sorted(cat_tot)
        },
        "results": rows,
    }
    path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=["ollama", "gemini"], required=True)
    parser.add_argument("--limit", type=int, default=60)
    parser.add_argument("--delay", type=float, default=0.0)
    parser.add_argument("--checkpoint", type=Path, required=True)
    args = parser.parse_args()
    summary = asyncio.run(
        run_live_evaluation(
            provider=args.provider,
            limit=args.limit,
            delay_seconds=args.delay,
            checkpoint_path=args.checkpoint,
        )
    )
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2))


if __name__ == "__main__":
    main()
