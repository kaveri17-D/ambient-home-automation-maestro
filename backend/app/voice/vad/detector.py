"""Voice Activity Detection (VAD) adapter with local energy VAD and optional Silero VAD."""

from __future__ import annotations

import logging
import math
from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.core.config import get_settings
from app.voice.audio_capture.processor import AudioFrame

logger = logging.getLogger("ziva.vad")


@dataclass(slots=True)
class VADResult:
    speech_detected: bool
    speech_ratio: float
    rms_energy: float
    peak_amplitude: float
    provider: str
    active_frames: int
    total_frames: int


class BaseVADAdapter(ABC):
    """Abstract interface for Voice Activity Detection backends."""

    @abstractmethod
    def detect(self, frame: AudioFrame) -> VADResult:
        """Analyze an audio frame and return speech activity metrics."""


class EnergyVADAdapter(BaseVADAdapter):
    """Deterministic local 20ms-window RMS energy VAD (CPU-only, zero model downloads)."""

    def __init__(self, energy_threshold: float = 0.015, provider_name: str = "energy_local") -> None:
        self.energy_threshold = energy_threshold
        self.provider_name = provider_name

    def detect(self, frame: AudioFrame) -> VADResult:
        samples = frame.pcm16_samples
        if not samples:
            # For compressed WebM payloads without decoded PCM, treat non-empty container as speech candidate
            non_empty = len(frame.raw_bytes) > 64
            return VADResult(
                speech_detected=non_empty,
                speech_ratio=1.0 if non_empty else 0.0,
                rms_energy=0.0,
                peak_amplitude=0.0,
                provider=self.provider_name,
                active_frames=1 if non_empty else 0,
                total_frames=1,
            )

        window_size = max(160, int(frame.sample_rate * 0.02))  # 20ms window
        total_frames = 0
        active_frames = 0
        sum_sq_all = 0.0
        peak = 0

        for idx in range(0, len(samples), window_size):
            chunk = samples[idx : idx + window_size]
            if not chunk:
                continue
            total_frames += 1
            sq = sum((s / 32768.0) ** 2 for s in chunk)
            sum_sq_all += sq
            rms = math.sqrt(sq / len(chunk))
            if rms >= self.energy_threshold:
                active_frames += 1
            local_peak = max(abs(s) for s in chunk)
            if local_peak > peak:
                peak = local_peak

        overall_rms = math.sqrt(sum_sq_all / len(samples))
        ratio = active_frames / float(max(1, total_frames))
        return VADResult(
            speech_detected=active_frames >= 1,
            speech_ratio=round(ratio, 3),
            rms_energy=round(overall_rms, 4),
            peak_amplitude=round(peak / 32768.0, 4),
            provider=self.provider_name,
            active_frames=active_frames,
            total_frames=total_frames,
        )


class SileroVADAdapter(BaseVADAdapter):
    """Silero VAD adapter that uses silero-vad when installed, or degrades cleanly to EnergyVAD."""

    def __init__(self, energy_threshold: float = 0.015) -> None:
        self._fallback = EnergyVADAdapter(
            energy_threshold=energy_threshold, provider_name="energy_fallback"
        )
        self._model = None
        try:
            import silero_vad  # type: ignore[import-not-found]

            self._model = silero_vad.load_silero_vad()
            logger.info("Silero VAD model loaded successfully.")
        except Exception as exc:
            logger.info("Silero VAD unavailable (%s); using local EnergyVAD fallback.", exc)

    def detect(self, frame: AudioFrame) -> VADResult:
        if self._model is None or not frame.pcm16_samples:
            return self._fallback.detect(frame)
        try:
            import torch  # type: ignore[import-not-found]
            from silero_vad import get_speech_timestamps  # type: ignore[import-not-found]

            tensor = torch.tensor([s / 32768.0 for s in frame.pcm16_samples], dtype=torch.float32)
            rate = frame.sample_rate if frame.sample_rate in {8000, 16000} else 16000
            timestamps = get_speech_timestamps(tensor, self._model, sampling_rate=rate)
            speech_samples = sum(t["end"] - t["start"] for t in timestamps)
            ratio = speech_samples / float(max(1, len(frame.pcm16_samples)))
            return VADResult(
                speech_detected=len(timestamps) > 0,
                speech_ratio=round(ratio, 3),
                rms_energy=self._fallback.detect(frame).rms_energy,
                peak_amplitude=self._fallback.detect(frame).peak_amplitude,
                provider="silero_vad",
                active_frames=len(timestamps),
                total_frames=max(1, len(timestamps)),
            )
        except Exception as exc:
            logger.warning("Silero VAD inference failed (%s); falling back to EnergyVAD.", exc)
            return self._fallback.detect(frame)


def get_vad_adapter() -> BaseVADAdapter:
    settings = get_settings()
    if settings.VOICE_VAD_PROVIDER == "silero":
        return SileroVADAdapter(energy_threshold=settings.VOICE_VAD_ENERGY_THRESHOLD)
    return EnergyVADAdapter(energy_threshold=settings.VOICE_VAD_ENERGY_THRESHOLD)
