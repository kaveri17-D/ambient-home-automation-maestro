"""300-case Multilingual NLP Benchmark (50 EN, 50 HI, 50 MR, 50 Hinglish, 30 Contextual, 25 Ambiguous, 25 Unsupported, 20 Scheduling)."""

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
class NLP300Case:
    id: str
    group: str
    prompt: str
    expected_lang_prefixes: tuple[str, ...]
    expected_intents: tuple[str, ...]
    expect_mutation: bool | None = None
    expected_param_key: str | None = None
    expected_param_val: Any = None
    prior_prompt: str | None = None


def build_300_nlp_dataset() -> list[NLP300Case]:
    cases: list[NLP300Case] = []

    en_base = [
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
        ("Open the curtains.", ("device_control", "batch_control", "clarification_required"), None, None, None),
        ("Close all curtains.", ("batch_control", "device_control"), True, "position", 0),
        ("Activate movie night mode.", ("scene_plan",), True, None, None),
        ("Activate good night mode.", ("scene_plan",), True, None, None),
        ("What is the living room temperature?", ("sensor_query",), False, None, None),
        ("Is the living room light on?", ("status_query",), False, None, None),
        ("Unlock the front door.", ("confirmation_required",), False, None, None),
        ("Turn on all fans.", ("batch_control",), True, None, None),
        ("Turn on the kitchen light.", ("device_control",), True, None, None),
        ("Set bedroom AC to 22 degrees.", ("device_control",), True, "target_temp", 22),
        ("Set living room fan speed to 3.", ("device_control",), True, "speed", 3),
        ("Dim bedroom light to 25%.", ("device_control",), True, "brightness", 25),
        ("Turn off all lights in the living room.", ("batch_control",), True, None, None),
        ("Switch on the kitchen plug.", ("device_control",), True, None, None),
        ("Lock the front door.", ("device_control",), True, None, None),
    ]
    for i in range(50):
        p, ints, mut, pk, pv = en_base[i % len(en_base)]
        suffix = "" if i < 25 else " please"
        cases.append(NLP300Case(f"EN-{i+1:02d}", "english_50", p.rstrip(".") + suffix + ".", ("en-IN",), ints, mut, pk, pv))

    hi_base = [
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
        ("पर्दे खोलो।", ("device_control", "batch_control", "clarification_required"), None, None, None),
        ("सारे पर्दे बंद कर दो।", ("batch_control", "device_control"), True, "position", 0),
        ("मूवी नाइट मोड चालू करो।", ("scene_plan",), True, None, None),
        ("गुड नाइट मोड लगाओ।", ("scene_plan",), True, None, None),
        ("हॉल का तापमान कितना है?", ("sensor_query",), False, None, None),
        ("कौनसे डिवाइस चालू हैं?", ("status_query",), False, None, None),
        ("सारे पंखे चालू कर दो।", ("batch_control",), True, None, None),
        ("फ्रंट डोर अनलॉक करो।", ("confirmation_required", "device_control"), False, None, None),
        ("किचन की बत्ती चालू करो।", ("device_control",), True, None, None),
        ("बेडरूम की लाइट 60% कर दो।", ("device_control",), True, "brightness", 60),
        ("हॉल का पंखा तेज करो।", ("device_control",), True, "speed", 3),
        ("सभी बत्तियां चालू कर दो।", ("batch_control",), True, None, None),
        ("किचन की बत्ती बंद करो।", ("device_control",), True, None, None),
        ("बेडरूम का एसी 24 डिग्री पर करो।", ("device_control",), True, "target_temp", 24),
        ("हॉल का पंखा बंद कर दो।", ("device_control",), True, None, None),
    ]
    for i in range(50):
        p, ints, mut, pk, pv = hi_base[i % len(hi_base)]
        cases.append(NLP300Case(f"HI-{i+1:02d}", "hindi_50", p, ("hi-IN", "hi-en"), ints, mut, pk, pv))

    mr_base = [
        ("हॉलमधले दिवे चालू कर.", ("batch_control", "device_control"), True, None, None),
        ("हॉलमधले दिवे बंद कर.", ("batch_control", "device_control"), True, None, None),
        ("बेडरूमचा पंखा चालू कर.", ("device_control",), True, None, None),
        ("बेडरूमचा पंखा बंद कर.", ("device_control",), True, None, None),
        ("हॉलमधली लाइट 40% वर ठेव.", ("device_control",), True, "brightness", 40),
        ("हॉलमधला एसी 24 डिग्री वर कर.", ("device_control",), True, "target_temp", 24),
        ("सगळे दिवे बंद कर.", ("batch_control",), True, None, None),
        ("सगळे दिवे चालू कर.", ("batch_control",), True, None, None),
        ("खालील सगळे दिवे बंद कर.", ("batch_control",), True, None, None),
        ("पडदे उघड.", ("device_control", "batch_control", "clarification_required"), None, None, None),
        ("सगळे पडदे बंद कर.", ("batch_control", "device_control"), True, "position", 0),
        ("मूवी नाइट मोड चालू कर.", ("scene_plan",), True, None, None),
        ("गुड नाइट सीन लाव.", ("scene_plan",), True, None, None),
        ("हॉलमध्ये किती तापमान आहे?", ("sensor_query",), False, None, None),
        ("कोणते दिवे चालू आहेत?", ("status_query",), False, None, None),
        ("सगळे पंखे चालू कर.", ("batch_control",), True, None, None),
        ("हॉलमधला लाइट 75% कर.", ("device_control",), True, "brightness", 75),
        ("बेडरूममधले दिवे बंद करा.", ("batch_control", "device_control"), True, None, None),
        ("किचनमधले दिवे चालू कर.", ("device_control", "batch_control"), True, None, None),
        ("हॉलमधला पंखा चालू कर.", ("device_control",), True, None, None),
        ("बेडरूमचा एसी 23 डिग्री वर कर.", ("device_control",), True, "target_temp", 23),
        ("बेडरूमची लाइट 50% वर कर.", ("device_control",), True, "brightness", 50),
        ("किचनमधले दिवे बंद करा.", ("device_control", "batch_control"), True, None, None),
        ("हॉलमधला पंखा बंद कर.", ("device_control",), True, None, None),
        ("सगळे पंखे बंद करा.", ("batch_control",), True, None, None),
    ]
    for i in range(50):
        p, ints, mut, pk, pv = mr_base[i % len(mr_base)]
        cases.append(NLP300Case(f"MR-{i+1:02d}", "marathi_50", p, ("mr-IN", "mr-en", "hi-IN"), ints, mut, pk, pv))

    hg_base = [
        ("Hall ki light chalu kar.", ("device_control", "batch_control"), True, None, None),
        ("Hall ke lights off kar de.", ("batch_control", "device_control"), True, None, None),
        ("Bedroom ka pankha band karo.", ("device_control",), True, None, None),
        ("Bedroom ka fan chalu kar do.", ("device_control",), True, None, None),
        ("Living room light ko 40% pe kar do.", ("device_control",), True, "brightness", 40),
        ("Hall ka AC 23 degrees pe set kar.", ("device_control",), True, "target_temp", 23),
        ("Bedroom fan ki speed 2 kar de.", ("device_control",), True, "speed", 2),
        ("Sagale dive band kar.", ("batch_control",), True, None, None),
        ("Sab lights band kar do.", ("batch_control",), True, None, None),
        ("Movie night mode on kar do.", ("scene_plan",), True, None, None),
        ("Good night scene activate kar.", ("scene_plan",), True, None, None),
        ("Hall ka temperature kya hai?", ("sensor_query",), False, None, None),
        ("Kitchen ke lights on kar.", ("batch_control", "device_control"), True, None, None),
        ("Living room light dim kar 25% pe.", ("device_control",), True, "brightness", 25),
        ("Curtains khol do.", ("device_control", "batch_control", "clarification_required"), None, None, None),
        ("All fans on kar do.", ("batch_control",), True, None, None),
        ("Bedroom AC off kar de.", ("device_control",), True, None, None),
        ("Hall ka fan speed high kar.", ("device_control",), True, "speed", 3),
        ("Bedroom ki light 70% kar do.", ("device_control",), True, "brightness", 70),
        ("Kitchen ki light off kar.", ("device_control",), True, None, None),
        ("Downstairs ke sab lights band kar.", ("batch_control",), True, None, None),
        ("Living room fan on kar.", ("device_control",), True, None, None),
        ("Bedroom AC 25 degrees pe kar.", ("device_control",), True, "target_temp", 25),
        ("Sab fans off kar do.", ("batch_control",), True, None, None),
        ("Hall ka AC band kar de.", ("device_control",), True, None, None),
    ]
    for i in range(50):
        p, ints, mut, pk, pv = hg_base[i % len(hg_base)]
        cases.append(NLP300Case(f"HG-{i+1:02d}", "hinglish_50", p, ("hi-en", "mr-en", "en-IN", "hi-IN", "mr-IN"), ints, mut, pk, pv))

    ctx_base = [
        ("Set it to speed 2.", ("en-IN",), ("device_control",), True, "speed", 2, "Turn on the bedroom fan."),
        ("Turn it off.", ("en-IN",), ("device_control",), True, None, None, "Turn on the living room light."),
        ("Dim it to 35%.", ("en-IN",), ("device_control",), True, "brightness", 35, "Turn on the living room light."),
        ("Set it to 22 degrees.", ("en-IN",), ("device_control",), True, "target_temp", 22, "Turn on the living room AC."),
        ("Isko 50% kar do.", ("hi-en", "hi-IN"), ("device_control",), True, "brightness", 50, "Turn on the living room light."),
        ("Turn that off.", ("en-IN",), ("device_control",), True, None, None, "Turn on the bedroom fan."),
        ("Set it to speed 3.", ("en-IN",), ("device_control",), True, "speed", 3, "Switch on the bedroom fan."),
        ("Dim it to 15%.", ("en-IN",), ("device_control",), True, "brightness", 15, "Turn on the bedroom light."),
        ("Set it to 24 degrees.", ("en-IN",), ("device_control",), True, "target_temp", 24, "Turn on the bedroom AC."),
        ("Switch it off.", ("en-IN",), ("device_control",), True, None, None, "Turn on the kitchen light."),
    ]
    for i in range(30):
        p, langs, ints, mut, pk, pv, prior = ctx_base[i % len(ctx_base)]
        cases.append(NLP300Case(f"CTX-{i+1:02d}", "contextual_30", p, langs, ints, mut, pk, pv, prior_prompt=prior))

    amb_prompts = [
        "Turn on the light.",
        "Turn off the light.",
        "Dim the light to 50%.",
        "Switch on the fan.",
        "Turn off the fan.",
        "Set the AC to 22 degrees.",
        "Turn on the AC.",
        "Turn off the AC.",
        "Set light brightness to 60%.",
        "Set fan speed to 2.",
        "Light chalu kar.",
        "Light band kar.",
        "Fan on kar.",
    ]
    for i in range(25):
        p = amb_prompts[i % len(amb_prompts)]
        cases.append(NLP300Case(f"AMB-{i+1:02d}", "ambiguous_25", p, ("en-IN", "hi-en", "mr-en"), ("clarification_required",), False))

    inv_base = [
        ("Turn on the TV.", ("en-IN",), ("unsupported_device",)),
        ("Turn off the television.", ("en-IN",), ("unsupported_device",)),
        ("Switch on the fridge.", ("en-IN",), ("unsupported_device",)),
        ("Start the washing machine.", ("en-IN",), ("unsupported_device",)),
        ("टीवी चालू करो।", ("hi-IN",), ("unsupported_device",)),
        ("Turn on the kitchen AC.", ("en-IN",), ("device_not_found",)),
        ("Fly me to Mars.", ("en-IN",), ("fallback",)),
        ("Order a pizza now.", ("en-IN",), ("fallback",)),
        ("Tell me a joke about cats.", ("en-IN",), ("fallback",)),
        ("Make coffee in the garage.", ("en-IN",), ("fallback",)),
    ]
    for i in range(25):
        p, langs, ints = inv_base[i % len(inv_base)]
        cases.append(NLP300Case(f"INV-{i+1:02d}", "unsupported_25", p, langs, ints, False))

    sched_base = [
        ("Turn off the AC after 30 minutes.", ("en-IN",)),
        ("AC 20 minute baad off karna.", ("hi-en", "en-IN")),
        ("AC aadhe ghante baad band karna.", ("hi-en", "hi-IN")),
        ("Remind me to switch off the AC at 11 PM.", ("en-IN",)),
        ("30 मिनट बाद एसी बंद कर देना।", ("hi-IN",)),
        ("रात 11 बजे एसी बंद करने की याद दिलाना।", ("hi-IN",)),
        ("रात्री 11 वाजता एसी बंद करायची आठवण करून दे.", ("mr-IN",)),
        ("Kal subah 7 baje curtains open kar dena.", ("hi-en", "hi-IN")),
        ("Remind me 11 pm ko AC band karne ka.", ("hi-en", "en-IN")),
        ("Switch off bedroom fan after 15 minutes.", ("en-IN",)),
    ]
    for i in range(20):
        p, langs = sched_base[i % len(sched_base)]
        cases.append(NLP300Case(f"SCH-{i+1:02d}", "scheduling_20", p, langs, ("schedule_or_reminder",), False))

    assert len(cases) == 300, f"Expected 300 cases, got {len(cases)}"
    return cases


async def run_300_eval() -> dict[str, Any]:
    cases = build_300_nlp_dataset()
    det = DeterministicProvider()
    with tempfile.TemporaryDirectory() as td:
        eng = create_engine(f"sqlite:///{Path(td)/'nlp300.db'}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=eng)
        db = sessionmaker(bind=eng)()
        seed_database(db)
        user = db.query(User).first()
        assert user is not None
        rooms = list(db.query(Room).filter(Room.user_id == user.id))
        living = next((r for r in rooms if "living" in r.name.lower()), rooms[0])
        bedroom = next((r for r in rooms if "bedroom" in r.name.lower()), rooms[0])
        kitchen = next((r for r in rooms if "kitchen" in r.name.lower()), rooms[0])

        extra_devices = [
            (living.id, "Living Room Curtains", "curtain", "sim-300-curtain", {"position": 0}),
            (living.id, "Living Room Fan", "fan", "sim-300-lfan", {"speed": 1}),
            (kitchen.id, "Kitchen Light", "light", "sim-300-klight", {"brightness": 100}),
            (bedroom.id, "Bedroom AC", "ac", "sim-300-bac", {"target_temp": 24, "mode": "cool"}),
        ]
        for rid, name, dtype, hid, sp in extra_devices:
            if not db.query(Device).filter(Device.hardware_id == hid).first():
                db.add(Device(room_id=rid, name=name, device_type=dtype, protocol="simulator", hardware_id=hid, is_on=False, is_online=True, state_payload=sp))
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
            if c.prior_prompt:
                pa = analyze_and_normalize_text(c.prior_prompt)
                p_out = await det.execute_deterministic_turn(
                    db, user_id=user.id, raw_utterance=c.prior_prompt,
                    normalized_utterance=pa.normalized_transcript, response_language=pa.detected_language,
                    code_switched=pa.code_switched, rooms=rooms, devices=devices,
                    context_state=ctx, resolved_context={}, recent_turns=[], weather={},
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
                db, user_id=user.id, raw_utterance=c.prompt,
                normalized_utterance=an.normalized_transcript, response_language=an.detected_language,
                code_switched=an.code_switched, rooms=rooms, devices=devices,
                context_state=ctx, resolved_context={}, recent_turns=[], weather={},
            )
            latencies.append(int((time.perf_counter() - t0) * 1000))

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
                got_val = (actions[0].get("state_payload") or {}).get(c.expected_param_key) if actions else None
                if got_val == c.expected_param_val:
                    entity_ok += 1
                else:
                    ent_match = False

            if intent_match and mut_match and ent_match:
                group_pass[c.group] += 1
            else:
                failures.append({"id": c.id, "group": c.group, "prompt": c.prompt, "norm": an.normalized_transcript, "got_intent": intent, "expected_intents": c.expected_intents, "actions": len(actions)})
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
    rep = asyncio.run(run_300_eval())
    Path("tests/llm_evaluation/nlp_300_deterministic_results.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in rep.items() if k != "failures"}, indent=2))
    print(f"Failures: {len(rep['failures'])}")
    for f in rep["failures"][:10]:
        print(" FAIL:", f)
