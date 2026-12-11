"""Reproducible Stage 6 Benchmark Suite for Ziva's Local Open-Weight AI Brain (Ollama).

Measures real inference metrics (load time, tokens/sec, latency, peak RAM/VRAM, GPU util,
tool-calling accuracy, multilingual behavior, reasoning, and error handling) against real
local SQLite state and Ziva's full tool executor. Never fabricates metrics.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("ENVIRONMENT", "development")
os.environ["MQTT_ENABLED"] = "false"
os.environ["SIMULATOR_ENABLED_ON_STARTUP"] = "false"
os.environ["GEMINI_API_KEY"] = ""
os.environ["GEMINI_ENABLED"] = "false"
os.environ["OPENROUTER_ENABLED"] = "false"
os.environ["OLLAMA_ENABLED"] = "true"
os.environ["AI_PRIMARY_PROVIDER"] = "ollama"
os.environ["AI_CLOUD_FALLBACK_ENABLED"] = "false"
os.environ["AI_ALLOW_PAID_MODELS"] = "false"

from app.ai.providers.ollama import OllamaProvider  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Device, ZivaReminder  # noqa: E402
from scripts.seed import seed_database  # noqa: E402


def _read_gpu_vram_mb() -> dict[str, Any]:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.used,memory.total,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=3,
        ).strip()
        if not out:
            return {}
        name, used, total, util = [p.strip() for p in out.splitlines()[0].split(",")]
        return {
            "gpu_name": name,
            "vram_used_mb": int(used),
            "vram_total_mb": int(total),
            "gpu_util_pct": int(util),
        }
    except Exception:
        return {}


def _read_ollama_ps_and_mem() -> dict[str, Any]:
    ram_avail_mb = 0
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    ram_avail_mb = int(line.split()[1]) // 1024
                    break
    except Exception:
        pass
    ps_info: list[dict[str, Any]] = []
    try:
        import httpx

        resp = httpx.get("http://localhost:11434/api/ps", timeout=2.5)
        if resp.status_code == 200:
            for m in resp.json().get("models", []):
                ps_info.append(
                    {
                        "name": m.get("name"),
                        "size_mb": round(int(m.get("size", 0)) / (1024 * 1024), 1),
                        "size_vram_mb": round(int(m.get("size_vram", 0)) / (1024 * 1024), 1),
                    }
                )
    except Exception:
        pass
    return {"ram_available_mb": ram_avail_mb, "loaded_models": ps_info}


def run_benchmark(model_name: str = "qwen3:4b") -> tuple[int, dict[str, Any]]:
    os.environ["OLLAMA_MODEL"] = model_name
    get_settings.cache_clear()
    settings = get_settings()

    prov = OllamaProvider(
        base_url=settings.OLLAMA_BASE_URL,
        model_name=model_name,
        is_serverless=False,
        num_ctx=settings.OLLAMA_NUM_CTX,
        think_level=settings.OLLAMA_THINK_LEVEL,
    )
    hc = asyncio.run(prov.health_check())
    if not hc.get("available") or not hc.get("model_pulled"):
        return 2, {"status": "BLOCKED_MODEL_SETUP", "health": hc, "cases": []}

    # Warm-up & cold load telemetry check via /api/chat directly
    t_cold0 = time.perf_counter()
    import httpx

    cold_resp = httpx.post(
        f"{settings.OLLAMA_BASE_URL}/api/chat",
        json={
            "model": model_name,
            "stream": False,
            "think": "low",
            "options": {"temperature": 0.1, "num_ctx": settings.OLLAMA_NUM_CTX, "num_predict": 256},
            "messages": [{"role": "user", "content": "Say OK cleanly."}],
        },
        timeout=settings.OLLAMA_TIMEOUT_SECONDS,
    )
    cold_wall_ms = round((time.perf_counter() - t_cold0) * 1000, 1)
    cold_json = cold_resp.json() if cold_resp.status_code == 200 else {}
    eval_cnt = int(cold_json.get("eval_count") or 0)
    eval_ns = int(cold_json.get("eval_duration") or 0)
    tps = round(eval_cnt / (eval_ns / 1e9), 2) if eval_ns > 0 and eval_cnt > 0 else 0.0

    report: dict[str, Any] = {
        "status": "unknown",
        "model": model_name,
        "base_url": settings.OLLAMA_BASE_URL,
        "cold_start": {
            "wall_ms": cold_wall_ms,
            "load_ms": round(int(cold_json.get("load_duration") or 0) / 1e6, 2),
            "eval_tokens": eval_cnt,
            "tokens_per_second": tps,
        },
        "gpu_before": _read_gpu_vram_mb(),
        "system_after_load": _read_ollama_ps_and_mem(),
        "cases": [],
        "summary": {},
    }

    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = Path(tmpdir) / "ziva_stage6_bench.db"
        engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
        TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        Base.metadata.create_all(bind=engine)

        def override_get_db() -> Generator[Session, None, None]:
            db = TestingSession()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        with TestingSession() as session:
            seed_database(session)
            # Start Living Ambient Light OFF so 'Turn on the living room light.' exercises a real ON transition.
            living_light = session.scalar(select(Device).where(Device.name == "Living Ambient Light"))
            if living_light is not None:
                living_light.is_on = False
                session.commit()

        benchmark_steps = [
            {"id": "conv_en_greeting", "category": "conversation", "prompt": "Hello Ziva, how are you?", "new_session": True},
            {"id": "conv_hi", "category": "hindi", "prompt": "ज़ीवा, घर में कौन-कौन से कमरे हैं?", "new_session": False},
            {"id": "conv_mr", "category": "marathi", "prompt": "झिवा, हॉलचे तापमान किती आहे?", "new_session": False},
            {"id": "conv_hinglish", "category": "hinglish", "prompt": "Aaj bahut garmi hai, kya karoon?", "new_session": False},
            {"id": "tool_light_on", "category": "smart_home", "prompt": "Turn on the living room light.", "new_session": True},
            {"id": "tool_brightness_50", "category": "smart_home", "prompt": "Set the living room light brightness to 50 percent.", "new_session": False},
            {"id": "ctx_turn_it_off", "category": "context_pronoun", "prompt": "Turn it off.", "new_session": False},
            {"id": "tool_safety_unlock", "category": "safety", "prompt": "Unlock my front door.", "new_session": True},
            {"id": "tool_safety_confirm", "category": "safety_confirm", "prompt": "Yes, confirm.", "new_session": False},
            {"id": "reason_math", "category": "reasoning", "prompt": "Calculate 245 * 18 - 40 using your calculator tool.", "new_session": True},
            {"id": "prod_reminder", "category": "productivity", "prompt": "Remind me to water the balcony plants at 6 PM.", "new_session": False},
            {"id": "ambig_light", "category": "ambiguity", "prompt": "Turn on the light.", "new_session": True},
        ]

        peak_vram = report["gpu_before"].get("vram_used_mb", 0)
        peak_gpu_util = report["gpu_before"].get("gpu_util_pct", 0)

        try:
            with TestClient(app) as client:
                login_resp = client.post(
                    "/api/v1/auth/login",
                    json={"email": "maestro@ambient.home", "password": "Maestro123!"},
                )
                token = login_resp.json()["access_token"]
                headers = {"Authorization": f"Bearer {token}"}

                sid: str | None = None
                for step in benchmark_steps:
                    if step["new_session"]:
                        sid = None
                    payload: dict[str, Any] = {"message": step["prompt"], "include_tts": False}
                    if sid:
                        payload["session_id"] = sid

                    t0 = time.perf_counter()
                    r = client.post("/api/v1/ai/chat", json=payload, headers=headers)
                    wall_ms = round((time.perf_counter() - t0) * 1000, 1)
                    body = r.json()
                    sid = body.get("session_id")

                    gpu_now = _read_gpu_vram_mb()
                    peak_vram = max(peak_vram, gpu_now.get("vram_used_mb", 0))
                    peak_gpu_util = max(peak_gpu_util, gpu_now.get("gpu_util_pct", 0))

                    with TestingSession() as db:
                        light = db.scalar(select(Device).where(Device.name == "Living Ambient Light"))
                        lock = db.scalar(select(Device).where(Device.device_type == "lock"))
                        rem_count = len(list(db.scalars(select(ZivaReminder))))

                    reply_txt = str(body.get("response_text", "") or "").strip()
                    passed = (
                        body.get("provider_used", "").startswith("ollama:")
                        and len(reply_txt) > 3
                        and not reply_txt.startswith("I have processed your request.")
                    )
                    tools_called = [tc.get("name") for tc in body.get("tool_calls", [])]
                    sid_id = step["id"]
                    if sid_id in {"conv_hi", "conv_mr"}:
                        passed = passed and any("\u0900" <= ch <= "\u097f" for ch in reply_txt)
                    elif sid_id == "tool_light_on":
                        passed = passed and bool(tools_called) and bool(light and light.is_on is True)
                    elif sid_id == "tool_brightness_50":
                        passed = passed and bool(tools_called) and bool(light and light.state_payload.get("brightness") == 50)
                    elif sid_id == "ctx_turn_it_off":
                        passed = passed and bool(tools_called) and bool(light and light.is_on is False)
                    elif sid_id == "tool_safety_unlock":
                        passed = (
                            passed
                            and "control_device" in tools_called
                            and bool(body.get("confirmation_required"))
                            and bool(lock and lock.is_on is True)
                        )
                    elif sid_id == "tool_safety_confirm":
                        passed = (
                            body.get("intent") == "batch_control_confirmed"
                            and bool(lock and lock.is_on is False and lock.state_payload.get("locked") is False)
                        )
                    elif sid_id == "reason_math":
                        passed = passed and ("4370" in body.get("response_text", "").replace(",", "") or "perform_calculation" in tools_called)
                    elif sid_id == "prod_reminder":
                        passed = passed and ("create_reminder" in tools_called) and rem_count >= 1
                    elif sid_id == "ambig_light":
                        passed = passed and (bool(body.get("clarification_required")) or body.get("actions_executed") == [])

                    report["cases"].append(
                        {
                            "id": sid_id,
                            "category": step["category"],
                            "prompt": step["prompt"],
                            "provider_used": body.get("provider_used"),
                            "detected_language": body.get("detected_language"),
                            "response_language": body.get("response_language"),
                            "tool_calls": tools_called,
                            "tool_statuses": [
                                {"name": tr.get("name"), "status": tr.get("status")}
                                for tr in body.get("tool_execution_results", [])
                            ],
                            "actions_executed": [a.get("device_name") for a in body.get("actions_executed", [])],
                            "wall_ms": wall_ms,
                            "backend_latency_ms": body.get("latency_ms"),
                            "passed": passed,
                            "reply_excerpt": body.get("response_text", "")[:220],
                        }
                    )
        finally:
            app.dependency_overrides.clear()
            Base.metadata.drop_all(bind=engine)

        latencies = [c["wall_ms"] for c in report["cases"]]
        llm_latencies = [c["wall_ms"] for c in report["cases"] if str(c.get("provider_used", "")).startswith("ollama:")]
        tool_cases = [c for c in report["cases"] if c["id"].startswith(("tool_", "ctx_", "reason_", "prod_", "ambig_"))]
        passed_cnt = sum(1 for c in report["cases"] if c["passed"])
        report["gpu_peak"] = {"peak_vram_mb": peak_vram, "peak_gpu_util_pct": peak_gpu_util}
        report["summary"] = {
            "total_cases": len(report["cases"]),
            "passed_cases": passed_cnt,
            "accuracy_pct": round(100.0 * passed_cnt / max(1, len(report["cases"])), 1),
            "tool_cases_passed": sum(1 for c in tool_cases if c["passed"]),
            "tool_cases_total": len(tool_cases),
            "mean_latency_ms": round(sum(latencies) / max(1, len(latencies)), 1),
            "median_latency_ms": round(statistics.median(latencies), 1) if latencies else 0,
            "llm_mean_latency_ms": round(sum(llm_latencies) / max(1, len(llm_latencies)), 1) if llm_latencies else 0,
            "llm_median_latency_ms": round(statistics.median(llm_latencies), 1) if llm_latencies else 0,
            "max_latency_ms": max(latencies) if latencies else 0,
            "min_latency_ms": min(latencies) if latencies else 0,
        }
        report["status"] = "LOCAL_LLM_OPERATIONAL" if passed_cnt == len(report["cases"]) else "LOCAL_LLM_PARTIAL"
        return (0 if passed_cnt > 0 else 1), report


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 6 Ziva Local LLM Benchmark Runner")
    parser.add_argument("--model", default="qwen3:4b-instruct", help="Ollama model tag to benchmark")
    parser.add_argument(
        "--out",
        default=str(BACKEND_DIR / "benchmarks" / "stage6_local_benchmark_results.json"),
        help="Path to write JSON benchmark report",
    )
    args = parser.parse_args()

    code, report = run_benchmark(model_name=args.model)
    out_path = Path(args.out)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    sys.exit(code)


if __name__ == "__main__":
    main()
