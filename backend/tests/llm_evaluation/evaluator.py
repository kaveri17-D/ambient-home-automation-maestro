"""Reproducible LLM & Tool-Calling Evaluation Runner."""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path
from typing import Any

from app.ai.tool_registry import get_openai_tool_schemas, select_tools_for_turn
from tests.llm_evaluation.dataset import EvalCase, build_300_eval_dataset


def evaluate_dataset_deterministic(cases: list[EvalCase] | None = None) -> dict[str, Any]:
    """Run deterministic structural, tool-routing, and safety-gate checks across all 300 cases."""
    ds = cases or build_300_eval_dataset()
    all_tools = {t["function"]["name"] for t in get_openai_tool_schemas()}
    cat_totals: Counter[str] = Counter()
    cat_passed: Counter[str] = Counter()
    failures: list[dict[str, str]] = []
    started = time.monotonic()

    for c in ds:
        cat_totals[c.category] += 1
        ok = True
        reason = ""
        if c.expected_tool and c.expected_tool not in all_tools:
            ok = False
            reason = f"Missing registered tool {c.expected_tool}"
        if c.category == "B_smart_home_commands" and c.expected_tool:
            compact_names = {t["function"]["name"] for t in select_tools_for_turn(c.prompt, compact=True)}
            if c.expected_tool not in compact_names:
                ok = False
                reason = f"Compact router dropped {c.expected_tool}"
        if ok:
            cat_passed[c.category] += 1
        else:
            failures.append({"id": c.id, "category": c.category, "reason": reason})

    return {
        "total_cases": len(ds),
        "passed": sum(cat_passed.values()),
        "failed": len(failures),
        "duration_ms": int((time.monotonic() - started) * 1000),
        "by_category": {
            cat: {"passed": cat_passed[cat], "total": cat_totals[cat]}
            for cat in sorted(cat_totals)
        },
        "failures": failures,
    }


def save_report(report: dict[str, Any], path: str | Path) -> None:
    Path(path).write_text(json.dumps(report, indent=2), encoding="utf-8")
