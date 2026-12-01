"""Stage 2.1 Live ASR, TTS, and Credential-Checked LLM Validation Benchmark."""

from __future__ import annotations

import asyncio
import json
import os
import resource
import subprocess
import time
import wave
from pathlib import Path
from typing import Any

import httpx

from app.core.config import get_settings
from app.voice.audio_capture.processor import validate_and_decode_audio
from app.voice.language_detection.detector import analyze_and_normalize_text
from app.voice.vad.detector import EnergyVADAdapter
from benchmarks.metrics import compute_cer, compute_wer

DEFAULT_HUMAN_SAMPLES_DIR = Path(
    "/home/system/.gemini/antigravity/brain/a0ad23c6-6b1d-44b6-a11d-5c3b23763fd9/scratch/human_samples"
)
DEFAULT_TTS_OUT_DIR = Path(
    "/home/system/.gemini/antigravity/brain/a0ad23c6-6b1d-44b6-a11d-5c3b23763fd9/scratch/tts_samples"
)

MULTILINGUAL_LLM_PROMPTS = [
    {"id": "llm_en", "lang": "en-IN", "prompt": "Turn on the living room light and tell me the status."},
    {"id": "llm_hi", "lang": "hi-IN", "prompt": "अरे ज़ीवा, पंखा बंद कर दो और तापमान बताओ।"},
    {"id": "llm_mr", "lang": "mr-IN", "prompt": "झिवा, हॉलमधले दिवे बंद कर."},
    {"id": "llm_hien", "lang": "hi-en", "prompt": "Ziva, it's too hot. AC thoda kam kar do."},
    {"id": "llm_mren", "lang": "mr-en", "prompt": "Ziva, bedroom fan chalu kar ahe."},
    {"id": "llm_romhi", "lang": "hi-IN", "prompt": "Pankha band kar aur batti chalu karo."},
    {"id": "llm_rommr", "lang": "mr-IN", "prompt": "Paus padtoy ka?"},
]

TTS_PROMPTS = [
    {"id": "tts_hi", "lang": "hi", "espeak_voice": "hi", "text": "पंखा बंद कर दिया है।"},
    {"id": "tts_mr", "lang": "mr", "espeak_voice": "mr", "text": "हॉलमधले दिवे बंद केले."},
    {"id": "tts_en", "lang": "en", "espeak_voice": "en-gb", "text": "All living room lights are now off."},
]


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return round(wf.getnframes() / float(wf.getframerate()), 3)


def benchmark_human_asr(samples_dir: Path, model: Any | None = None) -> dict[str, Any]:
    manifest_path = samples_dir / "manifest.json"
    if not manifest_path.exists():
        return {"status": "skipped_no_samples", "samples_dir": str(samples_dir)}

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    from faster_whisper import WhisperModel

    t_load0 = time.perf_counter()
    if model is None:
        model = WhisperModel("small", device="cpu", compute_type="int8")
    load_ms = round((time.perf_counter() - t_load0) * 1000, 1)

    rows: list[dict[str, Any]] = []
    for item in manifest:
        wav_path = Path(item["path"])
        t0 = time.perf_counter()
        segs_auto, info_auto = model.transcribe(str(wav_path), beam_size=1)
        hyp_auto = " ".join(s.text.strip() for s in segs_auto).strip()
        auto_ms = round((time.perf_counter() - t0) * 1000, 1)

        t1 = time.perf_counter()
        segs_hint, _ = model.transcribe(str(wav_path), language=item["lang"], beam_size=1)
        hyp_hint = " ".join(s.text.strip() for s in segs_hint).strip()
        hint_ms = round((time.perf_counter() - t1) * 1000, 1)
        print(
            f"[ASR] {item['id']} ({item['lang']}): auto={info_auto.language}({hyp_auto}) hinted={hyp_hint} ({hint_ms}ms)",
            flush=True,
        )

        rows.append(
            {
                "id": item["id"],
                "expected_lang": item["lang"],
                "reference": item["reference"],
                "audio_duration_s": _wav_duration(wav_path),
                "auto_detected_lang": info_auto.language,
                "auto_lang_prob": round(float(info_auto.language_probability), 3),
                "auto_transcript": hyp_auto,
                "auto_latency_ms": auto_ms,
                "hinted_transcript": hyp_hint,
                "hinted_wer": compute_wer(item["reference"], hyp_hint),
                "hinted_cer": compute_cer(item["reference"], hyp_hint),
                "hinted_latency_ms": hint_ms,
            }
        )

    lang_hits = sum(1 for r in rows if r["auto_detected_lang"] == r["expected_lang"])
    return {
        "provider": "faster-whisper-small (int8, CPU, MIT license)",
        "model_load_ms": load_ms,
        "sample_count": len(rows),
        "auto_lang_accuracy": round(lang_hits / max(1, len(rows)), 4),
        "mean_hinted_wer": round(sum(r["hinted_wer"] for r in rows) / max(1, len(rows)), 4),
        "mean_hinted_cer": round(sum(r["hinted_cer"] for r in rows) / max(1, len(rows)), 4),
        "mean_hinted_latency_ms": round(
            sum(r["hinted_latency_ms"] for r in rows) / max(1, len(rows)), 1
        ),
        "samples": rows,
    }


def benchmark_espeak_tts(tts_dir: Path, asr_model: Any | None = None) -> dict[str, Any]:
    tts_dir.mkdir(parents=True, exist_ok=True)
    vad = EnergyVADAdapter()
    rows: list[dict[str, Any]] = []
    for item in TTS_PROMPTS:
        out_wav = tts_dir / f"{item['id']}.wav"
        t0 = time.perf_counter()
        proc = subprocess.run(
            ["espeak-ng", "-v", item["espeak_voice"], "-w", str(out_wav), item["text"]],
            capture_output=True,
            text=True,
            check=False,
        )
        synth_ms = round((time.perf_counter() - t0) * 1000, 1)
        if proc.returncode != 0 or not out_wav.exists():
            rows.append({"id": item["id"], "status": "failed", "stderr": proc.stderr})
            continue

        raw = out_wav.read_bytes()
        frame = validate_and_decode_audio(raw, audio_format="wav")
        vad_res = vad.detect(frame)

        roundtrip_text = ""
        roundtrip_cer = None
        if asr_model is not None:
            segs, _ = asr_model.transcribe(str(out_wav), language=item["lang"], beam_size=1)
            roundtrip_text = " ".join(s.text.strip() for s in segs).strip()
            roundtrip_cer = compute_cer(item["text"], roundtrip_text)

        rows.append(
            {
                "id": item["id"],
                "lang": item["lang"],
                "voice": item["espeak_voice"],
                "input_text": item["text"],
                "synth_latency_ms": synth_ms,
                "duration_s": frame.duration_seconds,
                "wav_bytes": len(raw),
                "vad_speech_detected": vad_res.speech_detected,
                "roundtrip_whisper_transcript": roundtrip_text,
                "roundtrip_whisper_cer": roundtrip_cer,
            }
        )
    return {
        "provider": "espeak-ng (offline formant TTS, GPLv3)",
        "samples": rows,
    }


async def probe_remote_providers() -> dict[str, Any]:
    settings = get_settings()
    hf_token = os.getenv("HF_TOKEN", "").strip() or os.getenv("HUGGINGFACE_HUB_TOKEN", "").strip()
    gemini_key = settings.GEMINI_API_KEY.strip()
    sarvam_key = os.getenv("SARVAM_API_KEY", "").strip()

    status: dict[str, Any] = {
        "credentials_present": {
            "GEMINI_API_KEY": bool(gemini_key),
            "HF_TOKEN": bool(hf_token),
            "SARVAM_API_KEY": bool(sarvam_key),
            "VOICE_ASR_ENDPOINT": bool(settings.VOICE_ASR_ENDPOINT),
        }
    }

    async with httpx.AsyncClient(timeout=8.0) as client:
        # Probe HF Router for IndicConformer without inventing a key
        headers = {"Authorization": f"Bearer {hf_token}"} if hf_token else {}
        try:
            resp = await client.post(
                "https://router.huggingface.co/hf-inference/models/ai4bharat/indic-conformer-600m-multilingual",
                headers=headers,
                content=b"",
            )
            status["hf_indic_conformer_probe"] = {
                "http_status": resp.status_code,
                "detail": resp.text[:160],
                "blocked_reason": "missing_hf_token" if resp.status_code == 401 else None,
            }
        except Exception as exc:
            status["hf_indic_conformer_probe"] = {"error": str(exc)}

        # Probe Gemini Flash if key present
        if gemini_key:
            try:
                from langchain_core.messages import HumanMessage
                from langchain_google_genai import ChatGoogleGenerativeAI

                llm = ChatGoogleGenerativeAI(
                    model=settings.GEMINI_FLASH_MODEL, google_api_key=gemini_key, temperature=0.1
                )
                llm_rows = []
                for p in MULTILINGUAL_LLM_PROMPTS:
                    t0 = time.perf_counter()
                    r = await llm.ainvoke([HumanMessage(content=p["prompt"])])
                    llm_rows.append(
                        {
                            "id": p["id"],
                            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                            "response_preview": str(r.content)[:140],
                        }
                    )
                status["gemini_live_probe"] = {"status": "ok", "results": llm_rows}
            except Exception as exc:
                status["gemini_live_probe"] = {"status": "error", "detail": str(exc)}
        else:
            status["gemini_live_probe"] = {
                "status": "blocked_missing_credentials",
                "required_env": "GEMINI_API_KEY",
            }

    # Also measure local NLU + Normalizer on the exact same 7 conversational prompts
    local_nlu = []
    for p in MULTILINGUAL_LLM_PROMPTS:
        t0 = time.perf_counter()
        a = analyze_and_normalize_text(p["prompt"])
        local_nlu.append(
            {
                "id": p["id"],
                "expected_lang": p["lang"],
                "detected_lang": a.detected_language,
                "code_switched": a.code_switched,
                "normalized": a.normalized_transcript,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 3),
            }
        )
    status["local_multilingual_normalizer"] = local_nlu
    return status


def main() -> None:
    from faster_whisper import WhisperModel

    print("[Stage 2.1] Loading faster-whisper-small (int8 CPU)...", flush=True)
    t_load = time.perf_counter()
    whisper_model = WhisperModel("small", device="cpu", compute_type="int8")
    load_ms = round((time.perf_counter() - t_load) * 1000, 1)
    print(f"[Stage 2.1] Model loaded in {load_ms} ms", flush=True)

    asr_report = benchmark_human_asr(DEFAULT_HUMAN_SAMPLES_DIR, model=whisper_model)
    asr_report["model_load_ms"] = load_ms
    tts_report = benchmark_espeak_tts(DEFAULT_TTS_OUT_DIR, asr_model=whisper_model)
    remote_report = asyncio.run(probe_remote_providers())
    rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)

    combined = {
        "asr_human_speech": asr_report,
        "tts_offline_baseline": tts_report,
        "remote_and_llm_probes": remote_report,
        "process_peak_rss_mb": rss_mb,
    }
    out_file = Path(__file__).parent / "stage2_1_live_results.json"
    out_file.write_text(json.dumps(combined, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(combined, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
