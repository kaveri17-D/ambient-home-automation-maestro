"""Stage 7 Empirical ASR & Neural TTS Evaluation Script.

Benchmarks open-source, zero-token, offline-capable ASR and neural TTS models
across Indian languages, code-switching, noisy audio, and long utterances on the
target workstation (CPU int8/ONNX leaving 6 GB Quadro P3200 VRAM free for Qwen3-4B).
"""

from __future__ import annotations

import asyncio
import io
import json
import resource
import sys
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
from faster_whisper import WhisperModel
from huggingface_hub import hf_hub_download

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.voice.audio_capture.processor import validate_and_decode_audio  # noqa: E402
from app.voice.text_to_speech.tts_adapter import EspeakLocalTTSAdapter  # noqa: E402
from app.voice.vad.detector import EnergyVADAdapter  # noqa: E402
from benchmarks.metrics import compute_cer, compute_wer  # noqa: E402

HUMAN_MANIFEST = Path(
    "/home/system/.gemini/antigravity/brain/a0ad23c6-6b1d-44b6-a11d-5c3b23763fd9/scratch/human_samples/manifest.json"
)
CACHE_DIR = Path.home() / ".cache" / "ziva_models"
PIPER_CACHE = CACHE_DIR / "piper"
OUT_JSON = BACKEND_DIR / "benchmarks" / "stage7_voice_eval_results.json"

PIPER_VOICES = {
    "en_US-lessac-medium": (
        "en/en_US/lessac/medium/en_US-lessac-medium.onnx",
        "en/en_US/lessac/medium/en_US-lessac-medium.onnx.json",
    ),
    "hi_IN-rohan-medium": (
        "hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx",
        "hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx.json",
    ),
    "hi_IN-priyamvada-medium": (
        "hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx",
        "hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx.json",
    ),
    "te_IN-maya-medium": (
        "te/te_IN/maya/medium/te_IN-maya-medium.onnx",
        "te/te_IN/maya/medium/te_IN-maya-medium.onnx.json",
    ),
    "ml_IN-meera-medium": (
        "ml/ml_IN/meera/medium/ml_IN-meera-medium.onnx",
        "ml/ml_IN/meera/medium/ml_IN-meera-medium.onnx.json",
    ),
}

MMS_TTS_MODELS = {
    "mr": ("facebook/mms-tts-mar", "हॉलमधले दिवे बंद केले आहेत."),
    "hi": ("facebook/mms-tts-hin", "लिविंग रूम की बत्ती चालू कर दी है।"),
    "en": ("facebook/mms-tts-eng", "All living room lights are now turned off."),
    "bn": ("facebook/mms-tts-ben", "लिविंग रूम का लाइट बंद करो।"),  # replaced below with Bengali script
    "ta": ("facebook/mms-tts-tam", "அறையின் விளக்கை இயக்கவும்."),
    "te": ("facebook/mms-tts-tel", "గది లైట్ ఆన్ చేయండి."),
    "gu": ("facebook/mms-tts-guj", "લિવિંગ રૂમની લાઇટ ચાલુ કરો."),
    "kn": ("facebook/mms-tts-kan", "ಲಿವಿಂಗ್ ರೂಮ್ ಲೈಟ್ ಆನ್ ಮಾಡಿ."),
    "ml": ("facebook/mms-tts-mal", "ലിവിംഗ് റൂം ലൈറ്റ് ഓൺ ചെയ്യൂ."),
    "pa": ("facebook/mms-tts-pan", "ਲਿਵਿੰਗ ਰੂਮ ਦੀ ਲਾਈਟ ਚਾਲੂ ਕਰੋ।"),
}
MMS_TTS_MODELS["bn"] = ("facebook/mms-tts-ben", "লিভিং রুমের লাইট চালু করো।")


def _rss_mb() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)


def _download_piper_voice(voice_key: str) -> Path:
    PIPER_CACHE.mkdir(parents=True, exist_ok=True)
    onnx_repo_path, json_repo_path = PIPER_VOICES[voice_key]
    onnx_local = hf_hub_download(
        repo_id="rhasspy/piper-voices",
        filename=onnx_repo_path,
        local_dir=str(PIPER_CACHE),
    )
    hf_hub_download(
        repo_id="rhasspy/piper-voices",
        filename=json_repo_path,
        local_dir=str(PIPER_CACHE),
    )
    return Path(onnx_local)


def _synth_piper(voice: Any, text: str) -> tuple[bytes, float]:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        voice.synthesize_wav(text, wf)
    raw = buf.getvalue()
    with wave.open(io.BytesIO(raw), "rb") as wf:
        dur = round(wf.getnframes() / float(wf.getframerate()), 3)
    return raw, dur


def _synth_mms(model_id: str, text: str) -> tuple[bytes, float, float]:
    import torch
    from transformers import AutoTokenizer, VitsModel

    t0 = time.perf_counter()
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    model = VitsModel.from_pretrained(model_id)
    load_ms = round((time.perf_counter() - t0) * 1000, 1)

    t1 = time.perf_counter()
    inputs = tokenizer(text, return_tensors="pt")
    with torch.no_grad():
        waveform = model(**inputs).waveform[0].cpu().numpy()
    synth_ms = round((time.perf_counter() - t1) * 1000, 1)

    sr = int(model.config.sampling_rate)
    buf = io.BytesIO()
    sf.write(buf, waveform, sr, format="WAV", subtype="PCM_16")
    raw = buf.getvalue()
    dur = round(len(waveform) / float(sr), 3)
    return raw, dur, load_ms if synth_ms >= 0 else 0.0


def _add_noise_to_wav(wav_bytes: bytes, snr_db: float = 12.0) -> bytes:
    data, sr = sf.read(io.BytesIO(wav_bytes), dtype="float32")
    rms_sig = float(np.sqrt(np.mean(data**2))) + 1e-9
    rms_noise = rms_sig / (10.0 ** (snr_db / 20.0))
    rng = np.random.default_rng(42)
    noisy = np.clip(data + rng.normal(0.0, rms_noise, size=data.shape).astype(np.float32), -1.0, 1.0)
    out = io.BytesIO()
    sf.write(out, noisy, sr, format="WAV", subtype="PCM_16")
    return out.getvalue()


async def evaluate_tts(vad: EnergyVADAdapter, verifier_asr: WhisperModel) -> tuple[list[dict[str, Any]], dict[str, bytes]]:
    from piper import PiperVoice

    results: list[dict[str, Any]] = []
    sample_wavs: dict[str, bytes] = {}

    # 1. Baseline espeak-ng
    espeak = EspeakLocalTTSAdapter()
    for lang_code, prompt in [
        ("en-IN", "All living room lights are now turned off."),
        ("hi-IN", "लिविंग रूम की बत्ती चालू कर दी है।"),
        ("mr-IN", "हॉलमधले दिवे बंद केले आहेत."),
    ]:
        t0 = time.perf_counter()
        res = await espeak.synthesize(prompt, language=lang_code)
        ms = round((time.perf_counter() - t0) * 1000, 1)
        import base64

        raw = base64.b64decode(res.audio_base64 or "")
        frame = validate_and_decode_audio(raw, audio_format="wav")
        vad_ok = vad.detect(frame).speech_detected
        short_lang = lang_code.split("-")[0]
        segs, _ = verifier_asr.transcribe(io.BytesIO(raw), language=short_lang, beam_size=2)
        rt_text = " ".join(s.text.strip() for s in segs).strip()
        results.append(
            {
                "engine": "espeak-ng",
                "model": f"espeak-ng/{lang_code}",
                "language": short_lang,
                "prompt": prompt,
                "load_ms": 0.0,
                "synth_ms": ms,
                "duration_s": res.duration_seconds,
                "rtf": round((ms / 1000.0) / max(0.05, res.duration_seconds), 3),
                "vad_speech_detected": vad_ok,
                "round_trip_asr": rt_text,
                "round_trip_cer": round(compute_cer(prompt, rt_text), 4),
                "vram_mb": 0,
            }
        )

    # 2. Piper ONNX neural TTS
    for voice_key, lang_code, prompt in [
        ("en_US-lessac-medium", "en", "All living room lights are now turned off."),
        ("hi_IN-rohan-medium", "hi", "लिविंग रूम की बत्ती चालू कर दी है।"),
        ("hi_IN-priyamvada-medium", "hi", "लिविंग रूम की बत्ती चालू कर दी है।"),
        ("te_IN-maya-medium", "te", "గది లైట్ ఆన్ చేయండి."),
        ("ml_IN-meera-medium", "ml", "ലിവിംഗ് റൂം ലൈറ്റ് ഓൺ ചെയ്യൂ."),
    ]:
        try:
            onnx_path = _download_piper_voice(voice_key)
            t_load = time.perf_counter()
            voice = PiperVoice.load(str(onnx_path))
            load_ms = round((time.perf_counter() - t_load) * 1000, 1)

            t0 = time.perf_counter()
            raw, dur = _synth_piper(voice, prompt)
            synth_ms = round((time.perf_counter() - t0) * 1000, 1)

            frame = validate_and_decode_audio(raw, audio_format="wav")
            vad_ok = vad.detect(frame).speech_detected
            segs, _ = verifier_asr.transcribe(io.BytesIO(raw), language=lang_code, beam_size=2)
            rt_text = " ".join(s.text.strip() for s in segs).strip()

            if voice_key in {"en_US-lessac-medium", "hi_IN-rohan-medium"}:
                sample_wavs[f"piper_{lang_code}"] = raw

            results.append(
                {
                    "engine": "piper-onnx",
                    "model": voice_key,
                    "language": lang_code,
                    "prompt": prompt,
                    "load_ms": load_ms,
                    "synth_ms": synth_ms,
                    "duration_s": dur,
                    "rtf": round((synth_ms / 1000.0) / max(0.05, dur), 3),
                    "vad_speech_detected": vad_ok,
                    "round_trip_asr": rt_text,
                    "round_trip_cer": round(compute_cer(prompt, rt_text), 4),
                    "vram_mb": 0,
                }
            )
        except Exception as exc:
            results.append({"engine": "piper-onnx", "model": voice_key, "language": lang_code, "error": str(exc)})

    # 3. Facebook MMS-TTS VITS across 10 languages (especially Marathi!)
    import torch
    from transformers import AutoTokenizer, VitsModel

    for lang_code, (model_id, prompt) in MMS_TTS_MODELS.items():
        try:
            t_load = time.perf_counter()
            tok = AutoTokenizer.from_pretrained(model_id)
            mdl = VitsModel.from_pretrained(model_id)
            load_ms = round((time.perf_counter() - t_load) * 1000, 1)

            t0 = time.perf_counter()
            inputs = tok(prompt, return_tensors="pt")
            with torch.no_grad():
                wav_arr = mdl(**inputs).waveform[0].cpu().numpy()
            synth_ms = round((time.perf_counter() - t0) * 1000, 1)

            sr = int(mdl.config.sampling_rate)
            buf = io.BytesIO()
            sf.write(buf, wav_arr, sr, format="WAV", subtype="PCM_16")
            raw = buf.getvalue()
            dur = round(len(wav_arr) / float(sr), 3)
            frame = validate_and_decode_audio(raw, audio_format="wav")
            vad_ok = vad.detect(frame).speech_detected
            segs, _ = verifier_asr.transcribe(io.BytesIO(raw), language=lang_code, beam_size=2)
            rt_text = " ".join(s.text.strip() for s in segs).strip()

            sample_wavs[f"mms_{lang_code}"] = raw
            results.append(
                {
                    "engine": "mms-tts",
                    "model": model_id,
                    "language": lang_code,
                    "prompt": prompt,
                    "load_ms": load_ms,
                    "synth_ms": synth_ms,
                    "duration_s": dur,
                    "rtf": round((synth_ms / 1000.0) / max(0.05, dur), 3),
                    "vad_speech_detected": vad_ok,
                    "round_trip_asr": rt_text,
                    "round_trip_cer": round(compute_cer(prompt, rt_text), 4),
                    "vram_mb": 0,
                }
            )
            del tok, mdl
        except Exception as exc:
            results.append({"engine": "mms-tts", "model": model_id, "language": lang_code, "error": str(exc)})

    # 4. Kokoro-82M ONNX neural TTS (Apache 2.0, CPU ONNX)
    try:
        import httpx
        from kokoro_onnx import Kokoro

        kokoro_dir = CACHE_DIR / "kokoro"
        kokoro_dir.mkdir(parents=True, exist_ok=True)
        model_file = kokoro_dir / "kokoro-v1.0.onnx"
        voices_file = kokoro_dir / "voices-v1.0.bin"
        base_url = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
        for fname, fpath in [("kokoro-v1.0.onnx", model_file), ("voices-v1.0.bin", voices_file)]:
            if not fpath.exists():
                with httpx.stream("GET", f"{base_url}/{fname}", follow_redirects=True, timeout=60.0) as r:
                    r.raise_for_status()
                    with fpath.open("wb") as out:
                        for chunk in r.iter_bytes(65536):
                            out.write(chunk)

        t_load = time.perf_counter()
        kokoro = Kokoro(str(model_file), str(voices_file))
        load_ms = round((time.perf_counter() - t_load) * 1000, 1)

        for k_lang, voice_name, k_lang_arg, prompt in [
            ("en", "af_heart", "en-us", "All living room lights are now turned off."),
            ("hi", "hf_alpha", "hi", "लिविंग रूम की बत्ती चालू कर दी है।"),
        ]:
            try:
                t0 = time.perf_counter()
                samples, sr = kokoro.create(prompt, voice=voice_name, speed=1.0, lang=k_lang_arg)
                synth_ms = round((time.perf_counter() - t0) * 1000, 1)
                buf = io.BytesIO()
                sf.write(buf, samples, sr, format="WAV", subtype="PCM_16")
                raw = buf.getvalue()
                dur = round(len(samples) / float(sr), 3)
                frame = validate_and_decode_audio(raw, audio_format="wav")
                vad_ok = vad.detect(frame).speech_detected
                segs, _ = verifier_asr.transcribe(io.BytesIO(raw), language=k_lang, beam_size=2)
                rt_text = " ".join(s.text.strip() for s in segs).strip()
                results.append(
                    {
                        "engine": "kokoro-onnx",
                        "model": f"Kokoro-82M/{voice_name}",
                        "language": k_lang,
                        "prompt": prompt,
                        "load_ms": load_ms,
                        "synth_ms": synth_ms,
                        "duration_s": dur,
                        "rtf": round((synth_ms / 1000.0) / max(0.05, dur), 3),
                        "vad_speech_detected": vad_ok,
                        "round_trip_asr": rt_text,
                        "round_trip_cer": round(compute_cer(prompt, rt_text), 4),
                        "vram_mb": 0,
                    }
                )
            except Exception as exc:
                results.append({"engine": "kokoro-onnx", "model": f"Kokoro-82M/{voice_name}", "language": k_lang, "error": str(exc)})
        del kokoro
    except Exception as exc:
        results.append({"engine": "kokoro-onnx", "model": "Kokoro-82M", "error": str(exc)})

    return results, sample_wavs


def evaluate_asr_models(sample_wavs: dict[str, bytes]) -> dict[str, Any]:
    manifest = json.loads(HUMAN_MANIFEST.read_text(encoding="utf-8"))
    candidates = [
        ("faster-whisper-small", "small"),
        ("faster-whisper-medium", "medium"),
        ("faster-whisper-large-v3-turbo", "deepdml/faster-whisper-large-v3-turbo-ct2"),
    ]

    # Prepare extra spoken smart-home & stress test WAVs (noisy + long + mixed)
    stress_cases: list[dict[str, Any]] = []
    if "piper_en" in sample_wavs:
        stress_cases.append(
            {
                "id": "noisy_en_12db",
                "lang": "en",
                "ref": "All living room lights are now turned off.",
                "wav": _add_noise_to_wav(sample_wavs["piper_en"], snr_db=12.0),
            }
        )
    if "mms_mr" in sample_wavs:
        stress_cases.append(
            {
                "id": "noisy_mr_12db",
                "lang": "mr",
                "ref": MMS_TTS_MODELS["mr"][1],
                "wav": _add_noise_to_wav(sample_wavs["mms_mr"], snr_db=12.0),
            }
        )
    if "piper_hi" in sample_wavs:
        stress_cases.append(
            {
                "id": "noisy_hi_12db",
                "lang": "hi",
                "ref": MMS_TTS_MODELS["hi"][1],
                "wav": _add_noise_to_wav(sample_wavs["piper_hi"], snr_db=12.0),
            }
        )

    # Also test long English utterance via Piper
    from piper import PiperVoice

    en_onnx = _download_piper_voice("en_US-lessac-medium")
    en_voice = PiperVoice.load(str(en_onnx))
    long_text = (
        "Hey Ziva, please turn on the living room lights, set the brightness to sixty percent, "
        "switch on the bedroom fan, and remind me to check the front door lock at nine PM."
    )
    long_wav, _ = _synth_piper(en_voice, long_text)
    stress_cases.append({"id": "long_en_multitask", "lang": "en", "ref": long_text, "wav": long_wav})

    asr_summary: dict[str, Any] = {}
    for label, model_id in candidates:
        t_load = time.perf_counter()
        model = WhisperModel(model_id, device="cpu", compute_type="int8")
        load_ms = round((time.perf_counter() - t_load) * 1000, 1)

        human_rows: list[dict[str, Any]] = []
        for item in manifest:
            wav_path = str(item.get("path") or item["wav_path"])
            ref = str(item["reference"])
            exp_lang = str(item.get("lang") or item["language"])

            t0 = time.perf_counter()
            segs_auto, info_auto = model.transcribe(wav_path, beam_size=1)
            auto_text = " ".join(s.text.strip() for s in segs_auto).strip()
            auto_ms = round((time.perf_counter() - t0) * 1000, 1)

            t1 = time.perf_counter()
            segs_hint, _ = model.transcribe(wav_path, language=exp_lang, beam_size=1)
            hint_text = " ".join(s.text.strip() for s in segs_hint).strip()
            hint_ms = round((time.perf_counter() - t1) * 1000, 1)

            human_rows.append(
                {
                    "id": item["id"],
                    "expected_lang": exp_lang,
                    "reference": ref,
                    "auto_lang": info_auto.language,
                    "auto_lang_prob": round(float(info_auto.language_probability), 3),
                    "auto_text": auto_text,
                    "auto_ms": auto_ms,
                    "hint_text": hint_text,
                    "hint_wer": round(compute_wer(ref, hint_text), 4),
                    "hint_cer": round(compute_cer(ref, hint_text), 4),
                    "hint_ms": hint_ms,
                }
            )

        stress_rows: list[dict[str, Any]] = []
        for sc in stress_cases:
            t0 = time.perf_counter()
            segs, info = model.transcribe(io.BytesIO(sc["wav"]), language=sc["lang"], beam_size=2)
            txt = " ".join(s.text.strip() for s in segs).strip()
            ms = round((time.perf_counter() - t0) * 1000, 1)
            stress_rows.append(
                {
                    "id": sc["id"],
                    "lang": sc["lang"],
                    "detected_lang": info.language,
                    "transcript": txt,
                    "wer": round(compute_wer(sc["ref"], txt), 4),
                    "cer": round(compute_cer(sc["ref"], txt), 4),
                    "latency_ms": ms,
                }
            )

        n = len(human_rows)
        lid_correct = sum(1 for r in human_rows if r["auto_lang"] == r["expected_lang"])
        asr_summary[label] = {
            "model_id": model_id,
            "load_ms": load_ms,
            "human_lid_accuracy": round(lid_correct / float(max(1, n)), 4),
            "human_lid_correct": f"{lid_correct}/{n}",
            "human_mean_wer": round(sum(r["hint_wer"] for r in human_rows) / n, 4),
            "human_mean_cer": round(sum(r["hint_cer"] for r in human_rows) / n, 4),
            "human_mean_hint_ms": round(sum(r["hint_ms"] for r in human_rows) / n, 1),
            "human_max_hint_ms": max(r["hint_ms"] for r in human_rows),
            "human_samples": human_rows,
            "stress_samples": stress_rows,
            "rss_mb": _rss_mb(),
        }
        del model

    return asr_summary


async def main() -> None:
    vad = EnergyVADAdapter()
    # Use faster-whisper-large-v3-turbo as our round-trip ASR verifier for TTS intelligibility
    verifier_asr = WhisperModel("deepdml/faster-whisper-large-v3-turbo-ct2", device="cpu", compute_type="int8")
    tts_results, sample_wavs = await evaluate_tts(vad, verifier_asr)
    del verifier_asr

    asr_results = evaluate_asr_models(sample_wavs)
    payload = {
        "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "tts_evaluation": tts_results,
        "asr_evaluation": asr_results,
        "peak_rss_mb": _rss_mb(),
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Saved Stage 7 empirical results to", OUT_JSON)
    print("Peak RSS (MB):", payload["peak_rss_mb"])
    for k, v in asr_results.items():
        print(
            f"ASR [{k}]: LID={v['human_lid_correct']} ({v['human_lid_accuracy']}), "
            f"WER={v['human_mean_wer']}, CER={v['human_mean_cer']}, "
            f"mean_ms={v['human_mean_hint_ms']}, max_ms={v['human_max_hint_ms']}"
        )


if __name__ == "__main__":
    asyncio.run(main())
