"""In-memory audio input validation and PCM decoding for Ziva (zero disk writes)."""

from __future__ import annotations

import base64
import binascii
import io
import struct
import wave
from dataclasses import dataclass


class AudioValidationError(ValueError):
    """Raised when uploaded or streamed audio fails format, size, or duration checks."""


@dataclass(slots=True)
class AudioFrame:
    """Normalized in-memory audio representation."""

    pcm16_samples: list[int]
    raw_bytes: bytes
    sample_rate: int
    channels: int
    duration_seconds: float
    audio_format: str


def decode_base64_audio(audio_base64: str) -> bytes:
    """Decode base64 audio string (supporting optional data URI prefix)."""
    raw = audio_base64.strip()
    if "," in raw and raw.lower().startswith("data:"):
        raw = raw.split(",", 1)[1]
    try:
        return base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AudioValidationError("Invalid base64 audio payload.") from exc


def validate_and_decode_audio(
    raw_bytes: bytes,
    *,
    audio_format: str = "wav",
    sample_rate: int = 16000,
    channels: int = 1,
    max_bytes: int = 10_485_760,
    max_seconds: float = 60.0,
) -> AudioFrame:
    """Validate audio payload size, container format, and duration in memory."""
    if not raw_bytes:
        raise AudioValidationError("Audio payload cannot be empty.")
    if len(raw_bytes) > max_bytes:
        raise AudioValidationError(
            f"Audio payload exceeds maximum allowed size ({max_bytes} bytes)."
        )

    fmt = audio_format.lower().strip()
    if fmt not in {"wav", "pcm16", "webm", "ogg"}:
        raise AudioValidationError(f"Unsupported audio format '{audio_format}'.")

    if fmt == "wav":
        try:
            with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
                wav_channels = wf.getnchannels()
                wav_rate = wf.getframerate()
                sampwidth = wf.getsampwidth()
                n_frames = wf.getnframes()
                frames = wf.readframes(n_frames)
        except wave.Error as exc:
            raise AudioValidationError(f"Invalid WAV container: {exc}") from exc

        if wav_channels not in {1, 2}:
            raise AudioValidationError("Only mono or stereo WAV audio is supported.")
        if sampwidth != 2:
            raise AudioValidationError("Only 16-bit PCM WAV audio is supported.")
        if wav_rate < 8000 or wav_rate > 48000:
            raise AudioValidationError("WAV sample rate must be between 8000 and 48000 Hz.")

        duration = n_frames / float(wav_rate)
        if duration <= 0.0:
            raise AudioValidationError("Audio duration must be greater than 0 seconds.")
        if duration > max_seconds:
            raise AudioValidationError(
                f"Audio duration ({duration:.1f}s) exceeds limit ({max_seconds:.1f}s)."
            )

        sample_count = len(frames) // 2
        samples = list(struct.unpack(f"<{sample_count}h", frames[: sample_count * 2]))
        if wav_channels == 2:
            # Downmix stereo to mono cleanly
            samples = [(samples[i] + samples[i + 1]) // 2 for i in range(0, len(samples) - 1, 2)]

        return AudioFrame(
            pcm16_samples=samples,
            raw_bytes=raw_bytes,
            sample_rate=wav_rate,
            channels=wav_channels,
            duration_seconds=round(duration, 3),
            audio_format="wav",
        )

    if fmt == "pcm16":
        if channels not in {1, 2}:
            raise AudioValidationError("Channels must be 1 (mono) or 2 (stereo) for PCM16 audio.")
        if sample_rate < 8000 or sample_rate > 96000:
            raise AudioValidationError("Sample rate must be between 8000 and 96000 Hz for PCM16 audio.")
        if len(raw_bytes) % (2 * channels) != 0:
            raise AudioValidationError("PCM16 byte length must align with sample width and channels.")
        sample_count = len(raw_bytes) // 2
        samples = list(struct.unpack(f"<{sample_count}h", raw_bytes))
        if channels == 2:
            samples = [(samples[i] + samples[i + 1]) // 2 for i in range(0, len(samples) - 1, 2)]
        duration = len(samples) / float(sample_rate)
        if duration > max_seconds:
            raise AudioValidationError(
                f"Audio duration ({duration:.1f}s) exceeds limit ({max_seconds:.1f}s)."
            )
        return AudioFrame(
            pcm16_samples=samples,
            raw_bytes=raw_bytes,
            sample_rate=sample_rate,
            channels=channels,
            duration_seconds=round(duration, 3),
            audio_format="pcm16",
        )

    if fmt == "ogg":
        if len(raw_bytes) < 4 or raw_bytes[:4] != b"OggS":
            raise AudioValidationError("Invalid Ogg audio header.")
        return AudioFrame(
            pcm16_samples=[],
            raw_bytes=raw_bytes,
            sample_rate=sample_rate,
            channels=channels,
            duration_seconds=0.0,
            audio_format="ogg",
        )

    # WebM/Opus container envelope validation (minimum EBML header 0x1A 0x45 0xDF 0xA3)
    if len(raw_bytes) < 4 or raw_bytes[:4] != b"\x1a\x45\xdf\xa3":
        raise AudioValidationError("Invalid WebM audio header.")
    return AudioFrame(
        pcm16_samples=[],
        raw_bytes=raw_bytes,
        sample_rate=sample_rate,
        channels=channels,
        duration_seconds=0.0,
        audio_format="webm",
    )
