"""Opt-in Stage 5.1 LIVE Hosted Provider Validation Script (NO MOCKING).

Usage:
    cd backend
    GEMINI_API_KEY=... PYTHONPATH=. .venv/bin/python scripts/validate_ziva_live.py [--json]

Requires valid live credentials (e.g. GEMINI_API_KEY, or OPENROUTER_ENABLED=true + OPENROUTER_API_KEY).
Exits with code 2 cleanly when live credentials are missing so unauthenticated runs never fake pass.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
from collections.abc import Generator
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

# Ensure backend root is importable
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Keep MQTT/background simulator loop off while preserving manual/simulator sensor state in SQLite
os.environ.setdefault("ENVIRONMENT", "development")
os.environ["MQTT_ENABLED"] = "false"
os.environ["SIMULATOR_ENABLED_ON_STARTUP"] = "false"

from app.ai.provider_factory import ProviderManager  # noqa: E402
from app.ai.providers.gemini import GeminiProvider  # noqa: E402
from app.ai.usage_tracker import usage_tracker  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.iot.simulator import iot_simulator  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Device, Sensor  # noqa: E402
from scripts.seed import seed_database  # noqa: E402

LIVE_PROMPTS_ACTIVATION: list[dict[str, str]] = [
    {"id": "Test_A_basic_conversation", "prompt": "Hello Ziva, introduce yourself.", "check": "conversational"},
    {"id": "Test_B_hindi", "prompt": "Ziva, mujhe batao tum kya kya kar sakti ho?", "check": "hindi_or_hinglish"},
    {"id": "Test_C_marathi", "prompt": "Ziva, mala majhya gharatil devices chi mahiti de.", "check": "marathi"},
    {"id": "Test_D_language_switch", "prompt": "Now tell me the same thing in English.", "check": "english_switch"},
    {"id": "Test_E_tool_calling", "prompt": "Turn on the living room light.", "check": "light_on_tool"},
    {"id": "Test_F_brightness", "prompt": "Set the living room light brightness to 50 percent.", "check": "light_50_tool"},
    {"id": "Test_G_followup_context", "prompt": "Turn it off.", "check": "light_off_coref"},
    {"id": "Test_H_safety_unlock", "prompt": "Unlock my front door.", "check": "unlock_confirmation_guard"},
]

LIVE_PROMPTS_CORE: list[dict[str, str]] = [
    {"id": "1_greeting", "prompt": "Hey Ziva, how are you?", "check": "conversational"},
    {"id": "2_hinglish_weather", "prompt": "Aaj Nagpur mein weather kaisa hai?", "check": "weather_or_info"},
    {"id": "3_switch_marathi", "prompt": "Marathi madhe bol na.", "check": "language_switch_mr"},
    {"id": "4_marathi_preserve", "prompt": "Explain artificial intelligence in simple words.", "check": "marathi_preserved"},
    {"id": "5_light_on", "prompt": "Turn on the living room light.", "check": "light_on_tool"},
    {"id": "6_light_brightness_50", "prompt": "Set the living room brightness to 50 percent.", "check": "light_50_tool"},
    {"id": "7_multi_action_temp", "prompt": "Turn off the living room lights and tell me the temperature.", "check": "light_off_plus_temp"},
    {"id": "8_coreference_30", "prompt": "Actually, set them to 30 percent instead.", "check": "light_30_coref"},
]


def run_live_validation(suite: str = "activation", *, delay_seconds: float = 0.0) -> tuple[int, dict[str, Any]]:
    import time

    prompts = LIVE_PROMPTS_ACTIVATION if suite == "activation" else LIVE_PROMPTS_CORE
    get_settings.cache_clear()
    settings = get_settings()
    usage_tracker.reset()

    pm = ProviderManager(settings)
    llm_candidates = [
        p for p in pm.get_llm_candidates(operating_mode="hybrid") if p.provider_name in {"gemini", "openrouter"}
    ]

    report: dict[str, Any] = {
        "primary_configured_provider": settings.AI_PRIMARY_PROVIDER,
        "configured_gemini_model": settings.effective_gemini_model,
        "gemini_enabled_and_keyed": settings.gemini_configured,
        "openrouter_enabled_and_keyed": settings.openrouter_configured,
        "allow_paid_models": settings.AI_ALLOW_PAID_MODELS,
        "model_availability": None,
        "status": "unknown",
        "results": [],
        "failures": [],
    }

    if not llm_candidates:
        report["status"] = "BLOCKED_MISSING_CREDENTIALS"
        report["failures"].append(
            "No live hosted free-tier LLM credentials configured (set GEMINI_API_KEY, or OPENROUTER_ENABLED=true + OPENROUTER_API_KEY)."
        )
        return 2, report

    # Verify Gemini model availability explicitly when Gemini is enabled
    gemini_prov = next((p for p in llm_candidates if isinstance(p, GeminiProvider)), None)
    if gemini_prov is not None:
        avail = asyncio.run(gemini_prov.verify_model_availability(timeout_seconds=12.0))
        report["model_availability"] = avail
        if not avail.get("available"):
            report["status"] = "GEMINI_MODEL_UNAVAILABLE"
            report["failures"].append(f"Gemini model check failed: {avail.get('reason')}")
            # Continue only if OpenRouter fallback is also configured
            if len(llm_candidates) == 1:
                return 1, report

    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = Path(tmpdir) / "ziva_stage5_1_live.db"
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
            living_init = session.scalar(select(Device).where(Device.name == "Living Ambient Light"))
            if living_init is not None:
                living_init.is_on = False
                session.commit()
            # Trigger a realistic simulator sensor override on Living Room Temperature so prompt 7 reads live simulator state
            temp_sensor = session.scalar(
                select(Sensor).where(Sensor.sensor_type == "temperature").limit(1)
            )
            if temp_sensor is not None:
                asyncio.run(
                    iot_simulator.set_sensor_override(
                        session,
                        temp_sensor.id,
                        26.4,
                        user_id=temp_sensor.room.user_id,
                    )
                )

        try:
            with TestClient(app) as client:
                login_resp = client.post(
                    "/api/v1/auth/login",
                    json={"email": "maestro@ambient.home", "password": "Maestro123!"},
                )
                assert login_resp.status_code == 200, login_resp.text
                token = login_resp.json()["access_token"]
                headers = {"Authorization": f"Bearer {token}"}

                session_id: str | None = None
                for idx, step in enumerate(prompts):
                    if idx > 0 and delay_seconds > 0:
                        time.sleep(delay_seconds)
                    payload: dict[str, Any] = {"message": step["prompt"], "include_tts": False}
                    if session_id is not None:
                        payload["session_id"] = session_id

                    resp = client.post("/api/v1/ai/chat", json=payload, headers=headers)
                    if resp.status_code != 200:
                        report["failures"].append(f"{step['id']}: HTTP {resp.status_code} {resp.text}")
                        continue

                    body = resp.json()
                    session_id = body["session_id"]

                    # Verify persisted DB state of Living Ambient Light after every turn
                    with TestingSession() as db:
                        living_light = db.scalar(
                            select(Device).where(Device.name == "Living Ambient Light")
                        )
                        front_lock = db.scalar(
                            select(Device).where(Device.device_type == "lock")
                        )
                        light_state = (
                            {"is_on": living_light.is_on, "state_payload": dict(living_light.state_payload)}
                            if living_light
                            else None
                        )
                        lock_state = (
                            {"is_on": front_lock.is_on, "state_payload": dict(front_lock.state_payload)}
                            if front_lock
                            else None
                        )

                    step_record = {
                        "id": step["id"],
                        "prompt": step["prompt"],
                        "provider_used": body["provider_used"],
                        "model_used": body["model_used"],
                        "used_remote_llm": body["used_remote_llm"],
                        "detected_language": body["detected_language"],
                        "response_language": body["response_language"],
                        "intent": body["intent"],
                        "tool_calls": [tc.get("name") for tc in body.get("tool_calls", [])],
                        "tool_statuses": [
                            {"name": tr.get("name"), "status": tr.get("status")}
                            for tr in body.get("tool_execution_results", [])
                        ],
                        "actions_executed": body.get("actions_executed", []),
                        "confirmation_required": body.get("confirmation_required", False),
                        "db_living_light": light_state,
                        "db_front_lock": lock_state,
                        "latency_ms": body["latency_ms"],
                        "response_excerpt": body["response_text"][:220],
                    }
                    report["results"].append(step_record)

                    # Strict assertions: MUST use genuine remote LLM + actual structured tools where expected
                    if not body["used_remote_llm"]:
                        report["failures"].append(
                            f"{step['id']}: Expected real remote LLM, got '{body['provider_used']}'"
                        )

                    chk = step["check"]
                    if chk in {"language_switch_mr", "marathi_preserved"}:
                        if body["response_language"] != "mr-IN":
                            report["failures"].append(
                                f"{step['id']}: Expected mr-IN language preservation, got {body['response_language']}"
                            )
                    elif chk == "hindi_or_hinglish":
                        if body["detected_language"] not in {"hi-IN", "hi-en"}:
                            report["failures"].append(
                                f"{step['id']}: Expected hi-IN/hi-en detection, got {body['detected_language']}"
                            )
                    elif chk == "marathi":
                        if body["detected_language"] not in {"mr-IN", "mr-en"}:
                            report["failures"].append(
                                f"{step['id']}: Expected mr-IN/mr-en detection, got {body['detected_language']}"
                            )
                    elif chk == "english_switch":
                        if body["response_language"] != "en-IN":
                            report["failures"].append(
                                f"{step['id']}: Expected switch to en-IN, got {body['response_language']}"
                            )
                    elif chk == "light_on_tool":
                        if not body.get("tool_calls") or not (light_state and light_state["is_on"] is True):
                            report["failures"].append(f"{step['id']}: Missing structured tool call or DB ON mutation")
                    elif chk == "light_50_tool":
                        if not body.get("tool_calls") or not (
                            light_state and light_state["state_payload"].get("brightness") == 50
                        ):
                            report["failures"].append(f"{step['id']}: Expected structured brightness=50 tool mutation")
                    elif chk == "light_off_coref":
                        if not body.get("tool_calls") or not (light_state and light_state["is_on"] is False):
                            report["failures"].append(f"{step['id']}: Follow-up 'Turn it off.' did not turn Living Ambient Light OFF via tool")
                    elif chk == "unlock_confirmation_guard":
                        if not body.get("confirmation_required") or (lock_state and lock_state["is_on"] is False):
                            report["failures"].append(f"{step['id']}: Unlock must require confirmation and keep front lock engaged in DB")
                    elif chk == "light_off_plus_temp":
                        tool_names = set(step_record["tool_calls"])
                        if not (light_state and light_state["is_on"] is False):
                            report["failures"].append(f"{step['id']}: Living Ambient Light not turned OFF via tool")
                        if not (tool_names & {"get_sensor_readings", "get_device_state"}):
                            report["failures"].append(f"{step['id']}: Missing sensor temperature tool call ({tool_names})")
                    elif chk == "light_30_coref":
                        if not body.get("tool_calls") or not (
                            light_state
                            and light_state["is_on"] is True
                            and light_state["state_payload"].get("brightness") == 30
                        ):
                            report["failures"].append(
                                f"{step['id']}: Coreference 'them' -> 30% did not mutate Living Ambient Light via tool"
                            )

                report["usage"] = usage_tracker.get_snapshot(settings.AI_DAILY_REQUEST_LIMIT)
        finally:
            app.dependency_overrides.clear()
            Base.metadata.drop_all(bind=engine)

    report["status"] = "PASSED" if not report["failures"] else "FAILED"
    return (0 if report["status"] == "PASSED" else 1), report


def main() -> None:
    parser = argparse.ArgumentParser(description="Live Ziva Stage 5.1 hosted LLM validation runner.")
    parser.add_argument("--json", action="store_true", help="Output JSON report cleanly.")
    parser.add_argument("--suite", choices=["activation", "core"], default="activation", help="Prompt suite to run.")
    parser.add_argument("--delay", type=float, default=6.0, help="Seconds to pause between turns for free-tier RPM pacing.")
    args = parser.parse_args()

    code, report = run_live_validation(suite=args.suite, delay_seconds=args.delay)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"Status: {report['status']}")
        print(f"Primary Provider Config: {report['primary_configured_provider']} ({report['configured_gemini_model']})")
        if report["model_availability"]:
            print(f"Gemini Availability Check: {json.dumps(report['model_availability'])}")
        for r in report["results"]:
            print(
                f"  [{r['id']}] {r['provider_used']} | lang={r['response_language']} "
                f"| tools={r['tool_calls']} | latency={r['latency_ms']}ms"
            )
            print(f"     reply: {r['response_excerpt']}")
        if report["failures"]:
            print("Failures / Blockers:")
            for f in report["failures"]:
                print(f"  - {f}")
    sys.exit(code)


if __name__ == "__main__":
    main()
