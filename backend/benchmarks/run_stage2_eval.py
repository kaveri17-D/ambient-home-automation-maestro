"""Reproducible Stage 2 evaluation script for Ziva multilingual voice & tool pipeline."""

from __future__ import annotations

import io
import json
import math
import random
import resource
import statistics
import struct
import time
import wave
from pathlib import Path
from typing import Any

from app.agents.maestro_graph import _deterministic_intent, _deterministic_plan
from app.core.config import get_settings
from app.voice.audio_capture.processor import validate_and_decode_audio
from app.voice.language_detection.detector import analyze_and_normalize_text
from app.voice.vad.detector import EnergyVADAdapter, SileroVADAdapter
from benchmarks.metrics import compute_cer, compute_wer

BENCH_ROOMS = [
    {"id": 1, "name": "Living Room", "is_occupied": True, "target_temp": 22.5},
    {"id": 2, "name": "Master Bedroom", "is_occupied": False, "target_temp": 21.5},
    {"id": 3, "name": "Kitchen", "is_occupied": False, "target_temp": 23.0},
]

BENCH_DEVICES = [
    {"id": 1, "room_id": 1, "name": "Living Ambient Light", "device_type": "light", "is_on": False},
    {"id": 2, "room_id": 1, "name": "Living Room AC", "device_type": "ac", "is_on": False},
    {"id": 5, "room_id": 2, "name": "Bedroom Ceiling Fan", "device_type": "fan", "is_on": False},
    {"id": 7, "room_id": 3, "name": "Kitchen Smart Plug", "device_type": "plug", "is_on": True},
]


def _synth_wav(amplitude: int, noise: int = 0, duration: float = 0.5, rate: int = 16000) -> bytes:
    random.seed(42)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        data = bytearray()
        for i in range(int(duration * rate)):
            tone = amplitude * math.sin(2 * math.pi * 440 * i / rate)
            jitter = random.randint(-noise, noise) if noise > 0 else 0
            val = max(-32767, min(32767, int(tone + jitter)))
            data.extend(struct.pack("<h", val))
        wf.writeframes(bytes(data))
    return buf.getvalue()


def run_benchmark() -> dict[str, Any]:
    root = Path(__file__).parent
    dataset = json.loads((root / "dataset_ziva_eval.json").read_text(encoding="utf-8"))
    settings = get_settings()

    # 1. VAD Evaluation
    vad_energy = EnergyVADAdapter(energy_threshold=settings.VOICE_VAD_ENERGY_THRESHOLD)
    vad_silero = SileroVADAdapter(energy_threshold=settings.VOICE_VAD_ENERGY_THRESHOLD)
    vad_cases = [
        ("clean_speech", _synth_wav(8000, noise=50), True),
        ("low_volume_speech", _synth_wav(1800, noise=120), True),
        ("silence", _synth_wav(0, noise=0), False),
        ("quiet_fan_hum", _synth_wav(0, noise=250), False),
    ]
    vad_results: list[dict[str, Any]] = []
    for name, wav_bytes, expected in vad_cases:
        t0 = time.perf_counter()
        frame = validate_and_decode_audio(wav_bytes, audio_format="wav")
        res = vad_energy.detect(frame)
        ms = round((time.perf_counter() - t0) * 1000, 3)
        vad_results.append(
            {
                "case": name,
                "expected_speech": expected,
                "predicted_speech": res.speech_detected,
                "correct": res.speech_detected == expected,
                "speech_ratio": res.speech_ratio,
                "rms_energy": res.rms_energy,
                "latency_ms": ms,
            }
        )

    # 2. Language ID, Code-Switching, Wake Word, Normalization & Tool Routing
    lang_correct = 0
    cs_correct = 0
    wake_correct = 0
    tool_total = 0
    tool_raw_correct = 0
    tool_norm_correct = 0
    latencies_ms: list[float] = []
    wer_scores: list[float] = []
    cer_scores: list[float] = []
    per_category: dict[str, dict[str, int]] = {}

    for item in dataset:
        cat = item["category"]
        per_category.setdefault(cat, {"total": 0, "lang_ok": 0, "tool_norm_ok": 0})
        per_category[cat]["total"] += 1

        t0 = time.perf_counter()
        analysis = analyze_and_normalize_text(item["utterance"])
        intent_raw = _deterministic_intent(analysis.command_text)
        actions_raw, _ = _deterministic_plan(analysis.command_text, intent_raw, BENCH_ROOMS, BENCH_DEVICES)

        intent_norm = _deterministic_intent(analysis.normalized_transcript)
        actions_norm, _ = _deterministic_plan(
            analysis.normalized_transcript, intent_norm, BENCH_ROOMS, BENCH_DEVICES
        )
        latencies_ms.append((time.perf_counter() - t0) * 1000)

        if analysis.detected_language == item["expected_lang"]:
            lang_correct += 1
            per_category[cat]["lang_ok"] += 1
        if analysis.code_switched == item["expected_code_switched"]:
            cs_correct += 1
        if analysis.wake_word_detected == item["expected_wake"]:
            wake_correct += 1

        wer_scores.append(compute_wer(item["utterance"], item["asr_simulated_noisy"]))
        cer_scores.append(compute_cer(item["utterance"], item["asr_simulated_noisy"]))

        if item["expected_intent"] == "device_control" and item["expected_device_type"]:
            tool_total += 1
            dev_type_lookup = {d["id"]: d["device_type"] for d in BENCH_DEVICES}
            if any(
                dev_type_lookup.get(a["device_id"]) == item["expected_device_type"]
                and a["is_on"] == item["expected_is_on"]
                for a in actions_raw
            ):
                tool_raw_correct += 1
            if any(
                dev_type_lookup.get(a["device_id"]) == item["expected_device_type"]
                and a["is_on"] == item["expected_is_on"]
                for a in actions_norm
            ):
                tool_norm_correct += 1
                per_category[cat]["tool_norm_ok"] += 1

    rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
    total = len(dataset)
    report = {
        "dataset_size": total,
        "vad": {
            "energy_accuracy": round(sum(1 for r in vad_results if r["correct"]) / len(vad_results), 4),
            "silero_installed": vad_silero._model is not None,
            "cases": vad_results,
        },
        "multilingual_nlu_stage1": {
            "language_id_accuracy": round(lang_correct / total, 4),
            "code_switch_accuracy": round(cs_correct / total, 4),
            "wake_word_text_accuracy": round(wake_correct / total, 4),
            "simulated_noisy_asr_wer_mean": round(statistics.mean(wer_scores), 4),
            "simulated_noisy_asr_cer_mean": round(statistics.mean(cer_scores), 4),
            "tool_call_raw_accuracy": round(tool_raw_correct / max(1, tool_total), 4),
            "tool_call_normalized_accuracy": round(tool_norm_correct / max(1, tool_total), 4),
            "latency_ms_mean": round(statistics.mean(latencies_ms), 3),
            "latency_ms_p95": round(sorted(latencies_ms)[int(0.95 * (total - 1))], 3),
            "per_category": per_category,
        },
        "external_endpoints_status": {
            "remote_asr_endpoint": settings.VOICE_ASR_ENDPOINT or "not_configured_skipped",
            "gemini_llm": "configured" if settings.gemini_configured else "not_configured_skipped",
        },
        "process_rss_mb": rss_mb,
    }
    (root / "stage2_results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    out = run_benchmark()
    print(json.dumps(out, indent=2))
