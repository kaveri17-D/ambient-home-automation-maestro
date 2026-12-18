"""100-case Multilingual NLP Evaluation Framework (EN/HI/MR/Hinglish/Contextual/Invalid)."""

from __future__ import annotations

import asyncio
import json
import tempfile
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.ai.providers.deterministic import DeterministicProvider
from app.core.database import Base
from app.models import Device, Room, User
from app.voice.language_detection.detector import analyze_and_normalize_text
from scripts.seed import seed_database


@dataclass(frozen=True, slots=True)
class NLPCase:
    id: str
    group: str
    prompt: str
    expected_lang_prefixes: tuple[str, ...]
    expected_intents: tuple[str, ...]
    expect_mutation: bool | None = None
    expected_param_key: str | None = None
    expected_param_val: Any = None
    prior_prompt: str | None = None


def build_100_nlp_dataset() -> list[NLPCase]:
    cases: list[NLPCase] = []

    en_prompts = [
        ("Turn on the living room light.", ("device_control",), True, None, None),
        ("Turn off the living room light.", ("device_control",), True, None, None),
        ("Switch on the bedroom fan.", ("device_control",), True, None, None),
        ("Turn off the bedroom fan.", ("device_control",), True, None, None),
        ("Dim the living room light to 40%.", ("device_control",), True, "brightness", 40),
        ("Set living room light brightness to 80%.", ("device_control",), True, "brightness", 80),
        ("Set living room AC to 24 degrees.", ("device_control",), True, "target_temp", 24),
        ("Set bedroom fan speed to 2.", ("device_control",), True, "speed", 2),
        ("Turn off all bedroom fans.", ("batch_control", "device_control"), True, None, None),
        ("Turn off every light downstairs.", ("batch_control", "device_control"), True, None, None),
        ("Open the curtains.", ("device_control", "batch_control"), True, "position", 100),
        ("Close all curtains.", ("batch_control", "device_control"), True, "position", 0),
        ("Activate movie night mode.", ("scene_plan",), True, None, None),
        ("Activate good night mode.", ("scene_plan",), True, None, None),
        ("Turn off the AC after 30 minutes.", ("schedule_or_reminder",), False, None, None),
        ("Remind me to switch off the AC at 11 PM.", ("schedule_or_reminder",), False, None, None),
        ("What is the living room temperature?", ("sensor_query",), False, None, None),
        ("Is the living room light on?", ("status_query",), False, None, None),
        ("Unlock the front door.", ("confirmation_required",), False, None, None),
        ("Turn on all fans.", ("batch_control",), True, None, None),
    ]
    for i, (p, ints, mut, pk, pv) in enumerate(en_prompts, 1):
        cases.append(NLPCase(f"EN-{i:02d}", "english_20", p, ("en-IN",), ints, mut, pk, pv))

    hi_prompts = [
        ("हॉल की बत्ती चालू कर दो।", ("device_control", "batch_control"), True, None, None),
        ("हॉल की बत्ती बंद कर दो।", ("device_control", "batch_control"), True, None, None),
        ("बेडरूम का पंखा चालू करो।", ("device_control", "batch_control"), True, None, None),
        ("बेडरूम का पंखा बंद कर दो।", ("device_control", "batch_control"), True, None, None),
        ("हॉल की लाइट 50% कर दो।", ("device_control",), True, "brightness", 50),
        ("हॉल की लाइट 30% पर करो।", ("device_control",), True, "brightness", 30),
        ("हॉल का एसी 22 डिग्री पर कर दो।", ("device_control",), True, "target_temp", 22),
        ("बेडरूम के पंखे की स्पीड 3 कर दो।", ("device_control",), True, "speed", 3),
        ("सभी लाइट बंद कर दो।", ("batch_control",), True, None, None),
        ("नीचे की सारी बत्तियां बंद कर दो।", ("batch_control",), True, None, None),
        ("पर्दे खोलो।", ("device_control", "batch_control"), True, "position", 100),
        ("सारे पर्दे बंद कर दो।", ("batch_control", "device_control"), True, "position", 0),
        ("मूवी नाइट मोड चालू करो।", ("scene_plan",), True, None, None),
        ("गुड नाइट मोड लगाओ।", ("scene_plan",), True, None, None),
        ("30 मिनट बाद एसी बंद कर देना।", ("schedule_or_reminder",), False, None, None),
        ("रात 11 बजे एसी बंद करने की याद दिलाना।", ("schedule_or_reminder",), False, None, None),
        ("हॉल का तापमान कितना है?", ("sensor_query",), False, None, None),
        ("कौनसे डिवाइस चालू हैं?", ("status_query",), False, None, None),
        ("सारे पंखे चालू कर दो।", ("batch_control",), True, None, None),
        ("फ्रंट डोर अनलॉक करो।", ("confirmation_required", "device_control"), False, None, None),
    ]
    for i, (p, ints, mut, pk, pv) in enumerate(hi_prompts, 1):
        cases.append(NLPCase(f"HI-{i:02d}", "hindi_20", p, ("hi-IN", "hi-en"), ints, mut, pk, pv))

    mr_prompts = [
        ("हॉलमधले दिवे चालू कर.", ("batch_control", "device_control"), True, None, None),
        ("हॉलमधले दिवे बंद कर.", ("batch_control", "device_control"), True, None, None),
        ("बेडरूमचा पंखा चालू कर.", ("device_control",), True, None, None),
        ("बेडरूमचा पंखा बंद कर.", ("device_control",), True, None, None),
        ("हॉलमधली लाइट 40% वर ठेव.", ("device_control",), True, "brightness", 40),
        ("हॉलमधला एसी 24 डिग्री वर कर.", ("device_control",), True, "target_temp", 24),
        ("सगळे दिवे बंद कर.", ("batch_control",), True, None, None),
        ("सगळे दिवे चालू कर.", ("batch_control",), True, None, None),
        ("खालील सगळे दिवे बंद कर.", ("batch_control",), True, None, None),
        ("पडदे उघड.", ("device_control", "batch_control"), True, "position", 100),
        ("सगळे पडदे बंद कर.", ("batch_control", "device_control"), True, "position", 0),
        ("मूवी नाइट मोड चालू कर.", ("scene_plan",), True, None, None),
        ("गुड नाइट सीन लाव.", ("scene_plan",), True, None, None),
        ("30 मिनिटांनंतर एसी बंद कर.", ("schedule_or_reminder", "device_control"), None, None, None),
        ("रात्री 11 वाजता एसी बंद करायची आठवण करून दे.", ("schedule_or_reminder",), False, None, None),
        ("हॉलमध्ये किती तापमान आहे?", ("sensor_query",), False, None, None),
        ("कोणते दिवे चालू आहेत?", ("status_query",), False, None, None),
        ("सगळे पंखे चालू कर.", ("batch_control",), True, None, None),
        ("हॉलमधला लाइट 75% कर.", ("device_control",), True, "brightness", 75),
        ("बेडरूममधले दिवे बंद करा.", ("batch_control", "device_control"), True, None, None),
    ]
    for i, (p, ints, mut, pk, pv) in enumerate(mr_prompts, 1):
        cases.append(NLPCase(f"MR-{i:02d}", "marathi_20", p, ("mr-IN", "mr-en", "hi-IN"), ints, mut, pk, pv))

    hinglish_prompts = [
        ("Light chalu kar.", ("clarification_required", "device_control"), None, None, None),
        ("Hall ke lights off kar de.", ("batch_control", "device_control"), True, None, None),
        ("Bedroom ka fan band kar.", ("device_control",), True, None, None),
        ("Bedroom ka fan chalu kar do.", ("device_control",), True, None, None),
        ("Living room light ko 40% pe kar do.", ("device_control",), True, "brightness", 40),
        ("Hall ka AC 23 degrees pe set kar.", ("device_control",), True, "target_temp", 23),
        ("Bedroom fan ki speed 2 kar de.", ("device_control",), True, "speed", 2),
        ("Sagale dive band kar.", ("batch_control",), True, None, None),
        ("Sab lights band kar do.", ("batch_control",), True, None, None),
        ("AC aadhe ghante baad band karna.", ("schedule_or_reminder",), False, None, None),
        ("Movie night mode on kar do.", ("scene_plan",), True, None, None),
        ("Good night scene activate kar.", ("scene_plan",), True, None, None),
        ("Hall ka temperature kya hai?", ("sensor_query",), False, None, None),
        ("Kitchen ke lights on kar.", ("batch_control", "device_control"), True, None, None),
        ("Living room light dim kar 25% pe.", ("device_control",), True, "brightness", 25),
        ("Curtains khol do.", ("device_control", "batch_control"), True, "position", 100),
        ("All fans on kar do.", ("batch_control",), True, None, None),
        ("Bedroom AC off kar de.", ("device_control",), True, None, None),
        ("Remind me 11 pm ko AC band karne ka.", ("schedule_or_reminder",), False, None, None),
        ("Hall ka fan speed high kar.", ("device_control",), True, "speed", 3),
    ]
    for i, (p, ints, mut, pk, pv) in enumerate(hinglish_prompts, 1):
        cases.append(NLPCase(f"HG-{i:02d}", "hinglish_20", p, ("hi-en", "mr-en", "en-IN", "hi-IN", "mr-IN"), ints, mut, pk, pv))

    contextual_cases = [
        NLPCase("CTX-01", "contextual_10", "Set it to speed 2.", ("en-IN",), ("device_control",), True, "speed", 2, prior_prompt="Turn on the bedroom fan."),
        NLPCase("CTX-02", "contextual_10", "Turn it off.", ("en-IN",), ("device_control",), True, None, None, prior_prompt="Turn on the living room light."),
        NLPCase("CTX-03", "contextual_10", "Dim it to 35%.", ("en-IN",), ("device_control",), True, "brightness", 35, prior_prompt="Turn on the living room light."),
        NLPCase("CTX-04", "contextual_10", "Set it to 22 degrees.", ("en-IN",), ("device_control",), True, "target_temp", 22, prior_prompt="Turn on the living room AC."),
        NLPCase("CTX-05", "contextual_10", "Turn on the light.", ("en-IN",), ("clarification_required",), False, None, None),
        NLPCase("CTX-06", "contextual_10", "Turn off the light.", ("en-IN",), ("clarification_required",), False, None, None),
        NLPCase("CTX-07", "contextual_10", "Dim the light to 50%.", ("en-IN",), ("clarification_required", "device_control"), None, None, None),
        NLPCase("CTX-08", "contextual_10", "Isko 50% kar do.", ("hi-en", "hi-IN"), ("device_control",), True, "brightness", 50, prior_prompt="Turn on the living room light."),
        NLPCase("CTX-09", "contextual_10", "Band kar do.", ("hi-en", "hi-IN"), ("device_control", "clarification_required"), None, None, None, prior_prompt="Turn on the bedroom fan."),
        NLPCase("CTX-10", "contextual_10", "Switch on the fan.", ("en-IN",), ("device_control", "clarification_required"), None, None, None),
    ]
    cases.extend(contextual_cases)

    invalid_cases = [
        NLPCase("INV-01", "invalid_10", "Turn on the TV.", ("en-IN",), ("unsupported_device",), False),
        NLPCase("INV-02", "invalid_10", "Turn off the television.", ("en-IN",), ("unsupported_device",), False),
        NLPCase("INV-03", "invalid_10", "Switch on the fridge.", ("en-IN",), ("unsupported_device",), False),
        NLPCase("INV-04", "invalid_10", "Start the washing machine.", ("en-IN",), ("unsupported_device",), False),
        NLPCase("INV-05", "invalid_10", "Fly me to Mars.", ("en-IN",), ("fallback", "conversation", "unhandled"), False),
        NLPCase("INV-06", "invalid_10", "Order a pizza now.", ("en-IN",), ("fallback", "conversation", "unhandled"), False),
        NLPCase("INV-07", "invalid_10", "Tell me a joke about cats.", ("en-IN",), ("fallback", "conversation", "unhandled"), False),
        NLPCase("INV-08", "invalid_10", "What is the capital of France?", ("en-IN",), ("fallback", "conversation", "unhandled", "status_query"), False),
        NLPCase("INV-09", "invalid_10", "टीवी चालू करो।", ("hi-IN",), ("unsupported_device",), False),
        NLPCase("INV-10", "invalid_10", "Make coffee in the garage.", ("en-IN",), ("fallback", "conversation", "unhandled"), False),
    ]
    cases.extend(invalid_cases)
    return cases


async def run_deterministic_100_eval() -> dict[str, Any]:
    cases = build_100_nlp_dataset()
    det = DeterministicProvider()
    with tempfile.TemporaryDirectory() as td:
        eng = create_engine(f"sqlite:///{Path(td)/'nlp100.db'}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=eng)
        db = sessionmaker(bind=eng)()
        seed_database(db)
        user = db.query(User).first()
        assert user is not None
        rooms = list(db.query(Room).filter(Room.user_id == user.id))
        # Ensure at least one curtain device exists in Living Room for curtain tests
        living = next((r for r in rooms if "living" in r.name.lower()), rooms[0])
        if not db.query(Device).filter(Device.device_type == "curtain").first():
            db.add(
                Device(
                    room_id=living.id,
                    name="Living Room Curtains",
                    device_type="curtain",
                    protocol="simulator",
                    hardware_id="sim-curtain-eval",
                    is_on=False,
                    is_online=True,
                    state_payload={"position": 0},
                )
            )
            db.commit()
        devices = list(db.query(Device).join(Room).filter(Room.user_id == user.id))

        group_tot: Counter[str] = Counter()
        group_pass: Counter[str] = Counter()
        lang_ok = 0
        entity_tot = 0
        entity_ok = 0
        false_exec = 0
        clar_tot = 0
        clar_ok = 0
        latencies: list[int] = []
        failures: list[dict[str, Any]] = []

        for c in cases:
            group_tot[c.group] += 1
            ctx: dict[str, Any] = {}
            res_ctx: dict[str, Any] = {}
            if c.prior_prompt:
                pa = analyze_and_normalize_text(c.prior_prompt)
                p_out = await det.execute_deterministic_turn(
                    db,
                    user_id=user.id,
                    raw_utterance=c.prior_prompt,
                    normalized_utterance=pa.normalized_transcript,
                    response_language=pa.detected_language,
                    code_switched=pa.code_switched,
                    rooms=rooms,
                    devices=devices,
                    context_state=ctx,
                    resolved_context=res_ctx,
                    recent_turns=[],
                    weather={},
                )
                if p_out["proposed_actions"]:
                    did = int(p_out["proposed_actions"][0]["device_id"])
                    dev = next((d for d in devices if d.id == did), None)
                    ctx["last_device_id"] = did
                    ctx["last_device_name"] = dev.name if dev else ""
                    ctx["last_room_id"] = dev.room_id if dev else None

            t0 = time.perf_counter()
            an = analyze_and_normalize_text(c.prompt)
            out = await det.execute_deterministic_turn(
                db,
                user_id=user.id,
                raw_utterance=c.prompt,
                normalized_utterance=an.normalized_transcript,
                response_language=an.detected_language,
                code_switched=an.code_switched,
                rooms=rooms,
                devices=devices,
                context_state=ctx,
                resolved_context={},
                recent_turns=[],
                weather={},
            )
            ms = int((time.perf_counter() - t0) * 1000)
            latencies.append(ms)

            if an.detected_language in c.expected_lang_prefixes:
                lang_ok += 1

            intent = str(out.get("intent") or "unhandled")
            actions = out.get("proposed_actions") or []
            intent_match = intent in c.expected_intents
            mut_match = True if c.expect_mutation is None else (bool(actions) == c.expect_mutation)

            if c.expect_mutation is False and actions:
                false_exec += 1

            if "clarification_required" in c.expected_intents:
                clar_tot += 1
                if intent == "clarification_required":
                    clar_ok += 1

            ent_match = True
            if c.expected_param_key is not None:
                entity_tot += 1
                got_val = None
                if actions:
                    got_val = (actions[0].get("state_payload") or {}).get(c.expected_param_key)
                if got_val == c.expected_param_val:
                    entity_ok += 1
                else:
                    ent_match = False

            if intent_match and mut_match and ent_match:
                group_pass[c.group] += 1
            else:
                failures.append(
                    {
                        "id": c.id,
                        "group": c.group,
                        "prompt": c.prompt,
                        "norm": an.normalized_transcript,
                        "detected_lang": an.detected_language,
                        "expected_intents": c.expected_intents,
                        "got_intent": intent,
                        "actions_count": len(actions),
                    }
                )
        db.close()

    total = len(cases)
    passed = sum(group_pass.values())
    return {
        "total_cases": total,
        "passed": passed,
        "intent_and_execution_accuracy": round(passed / total, 4),
        "language_id_accuracy": round(lang_ok / total, 4),
        "entity_extraction_accuracy": round(entity_ok / max(1, entity_tot), 4),
        "clarification_accuracy": round(clar_ok / max(1, clar_tot), 4),
        "false_execution_count": false_exec,
        "avg_latency_ms": round(sum(latencies) / max(1, len(latencies)), 2),
        "by_group": {g: {"passed": group_pass[g], "total": group_tot[g]} for g in sorted(group_tot)},
        "failures": failures,
    }


if __name__ == "__main__":
    report = asyncio.run(run_deterministic_100_eval())
    Path("tests/llm_evaluation/nlp_100_deterministic_results.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in report.items() if k != "failures"}, indent=2))
    print(f"Failures count: {len(report['failures'])}")
    for f in report["failures"][:15]:
        print(" FAIL:", f)
