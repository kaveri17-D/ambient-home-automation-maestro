import { api } from "@/lib/api";

export type VoiceCapturePhase = "idle" | "speech_api" | "media_recorder" | "transcribing";

interface BrowserSpeechRecognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: {
    results: ArrayLike<{
      isFinal?: boolean;
      0?: { transcript?: string };
    }>;
  }) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

export interface DualVoiceCaptureOptions {
  lang: string;
  sessionUuid?: string | null;
  languageHint?: string;
  onPhaseChange: (phase: VoiceCapturePhase) => void;
  onInterimTranscript: (text: string) => void;
  onFinalTranscript: (text: string) => void;
  onError: (message: string) => void;
}

export interface VoiceCaptureHandle {
  stop: () => void;
}

function stopStreamTracks(stream: MediaStream | null): void {
  stream?.getTracks().forEach((track) => track.stop());
}

async function blobToBase64(blob: Blob): Promise<string> {
  const buf = await blob.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let binary = "";
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const slice = bytes.subarray(i, i + chunkSize);
    binary += String.fromCharCode(...slice);
  }
  return btoa(binary);
}

function formatMicAccessError(err: unknown): string {
  const name = err instanceof DOMException || err instanceof Error ? err.name : "MicError";
  const detail = err instanceof Error ? err.message : "";
  if (name === "NotAllowedError" || name === "PermissionDeniedError" || name === "SecurityError") {
    return `Microphone permission denied (${name}). Allow mic access in your browser's address bar (or open in a standalone Chrome/Edge tab outside the IDE preview).`;
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return `No microphone hardware detected on this device (${name}).`;
  }
  return `Microphone capture failed (${name}${detail ? `: ${detail}` : ""}).`;
}

export function startDualEngineVoiceCapture(options: DualVoiceCaptureOptions): VoiceCaptureHandle {
  let cancelled = false;
  let activeStream: MediaStream | null = null;
  let activeRecognition: BrowserSpeechRecognition | null = null;
  let activeRecorder: MediaRecorder | null = null;
  let recorderTimeout: ReturnType<typeof setTimeout> | null = null;

  const cleanupMedia = () => {
    if (recorderTimeout) {
      clearTimeout(recorderTimeout);
      recorderTimeout = null;
    }
    stopStreamTracks(activeStream);
    activeStream = null;
  };

  const runMediaRecorderFallback = (stream: MediaStream, speechErrCode: string) => {
    if (cancelled) {
      cleanupMedia();
      return;
    }
    if (typeof MediaRecorder === "undefined") {
      cleanupMedia();
      options.onPhaseChange("idle");
      options.onError(
        `Browser Speech API blocked (${speechErrCode}) and MediaRecorder is unavailable — use Chrome/Edge or type your command below.`
      );
      return;
    }

    const mimeCandidates = [
      { mime: "audio/webm;codecs=opus", format: "webm" as const },
      { mime: "audio/webm", format: "webm" as const },
      { mime: "audio/ogg;codecs=opus", format: "ogg" as const },
      { mime: "audio/ogg", format: "ogg" as const },
    ];
    const picked =
      mimeCandidates.find((c) => MediaRecorder.isTypeSupported(c.mime)) ||
      { mime: "", format: "webm" as const };

    const chunks: Blob[] = [];
    const recorder = picked.mime
      ? new MediaRecorder(stream, { mimeType: picked.mime })
      : new MediaRecorder(stream);
    activeRecorder = recorder;
    options.onPhaseChange("media_recorder");

    recorder.ondataavailable = (evt) => {
      if (evt.data && evt.data.size > 0) chunks.push(evt.data);
    };

    recorder.onstop = async () => {
      cleanupMedia();
      if (cancelled) {
        options.onPhaseChange("idle");
        return;
      }
      if (chunks.length === 0) {
        options.onPhaseChange("idle");
        options.onError(
          `No audio captured (${speechErrCode}) — check your mic input or type your command below.`
        );
        return;
      }

      options.onPhaseChange("transcribing");
      try {
        const blob = new Blob(chunks, { type: picked.mime || `audio/${picked.format}` });
        const b64 = await blobToBase64(blob);
        const res = await api.transcribeVoice({
          session_uuid: options.sessionUuid,
          audio_base64: b64,
          audio_format: picked.format,
          language_hint: options.languageHint || "auto",
        });
        if (cancelled) return;

        const transcript = (res.raw_transcript || "").trim();
        options.onPhaseChange("idle");
        if (transcript) {
          options.onFinalTranscript(transcript);
          return;
        }
        if (res.asr_status === "asr_model_unconfigured") {
          options.onError(
            `Browser Speech API is unavailable (${speechErrCode}) and no server ASR model is active on this host. Configure Gemini or Faster-Whisper ASR, use Chrome/Edge with Web Speech, or type your command below.`
          );
          return;
        }
        if (res.asr_status.startsWith("remote_error_")) {
          const code = res.asr_status.replace("remote_error_", "");
          const providerLabel = res.asr_provider || "Server ASR";
          options.onError(
            code === "401" || code === "403"
              ? `${providerLabel} rejected credentials (${code} Unauthorized) — check backend ASR key configuration or type your command below.`
              : `${providerLabel} returned HTTP ${code} — please try again or type your command below.`
          );
          return;
        }
        if (res.asr_status === "asr_request_failed" || res.asr_status === "audio_decode_error" || res.asr_status === "empty_audio") {
          const providerLabel = res.asr_provider || "Server ASR";
          options.onError(
            `${providerLabel} could not transcribe audio (${res.asr_status}) — please retry or type your command below.`
          );
          return;
        }
        if (!res.vad_speech_detected) {
          options.onError(
            "No speech detected in recorded audio (no-speech) — check your mic permissions or type your command below."
          );
          return;
        }
        options.onError(
          `Server transcription returned empty (${res.asr_status}) — type your command below.`
        );
      } catch (err) {
        if (cancelled) return;
        options.onPhaseChange("idle");
        options.onError(
          err instanceof Error
            ? `Audio transcription failed (${err.message}).`
            : "Audio transcription failed."
        );
      }
    };

    recorder.start();
    recorderTimeout = setTimeout(() => {
      if (recorder.state === "recording") {
        recorder.stop();
      }
    }, 6000);
  };

  void (async () => {
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      options.onPhaseChange("idle");
      options.onError(
        "Microphone capture requires HTTPS or localhost (`navigator.mediaDevices.getUserMedia` unavailable)."
      );
      return;
    }

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      options.onPhaseChange("idle");
      options.onError(formatMicAccessError(err));
      return;
    }

    if (cancelled) {
      stopStreamTracks(stream);
      return;
    }
    activeStream = stream;

    const win = window as unknown as {
      SpeechRecognition?: new () => BrowserSpeechRecognition;
      webkitSpeechRecognition?: new () => BrowserSpeechRecognition;
    };
    const Rec = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!Rec) {
      runMediaRecorderFallback(stream, "unsupported");
      return;
    }

    let gotSpeech = false;
    let latestTranscript = "";
    let submitted = false;
    let handedOffToRecorder = false;
    let handledError = false;

    try {
      const recognition = new Rec();
      recognition.lang = options.lang;
      recognition.continuous = false;
      recognition.interimResults = true;
      activeRecognition = recognition;
      options.onPhaseChange("speech_api");

      let speechWatchdog: ReturnType<typeof setTimeout> | null = setTimeout(() => {
        if (!gotSpeech && !submitted && !handedOffToRecorder && !handledError && !cancelled) {
          handedOffToRecorder = true;
          try {
            recognition.stop();
          } catch {
            // ignore stop errors
          }
          if (activeStream) {
            runMediaRecorderFallback(activeStream, "timeout");
          } else {
            options.onPhaseChange("idle");
            options.onError("Voice capture timed out — please try again or type your command.");
          }
        }
      }, 10000);
      const clearWatchdog = () => {
        if (speechWatchdog) {
          clearTimeout(speechWatchdog);
          speechWatchdog = null;
        }
      };

      recognition.onresult = (event) => {
        clearWatchdog();
        gotSpeech = true;
        let combined = "";
        let hasFinal = false;
        for (let i = 0; i < event.results.length; i++) {
          const item = event.results[i];
          combined += item?.[0]?.transcript || "";
          if (item?.isFinal) hasFinal = true;
        }
        const cleaned = combined.trim();
        latestTranscript = cleaned;
        options.onInterimTranscript(cleaned);
        if (hasFinal && cleaned && !submitted) {
          submitted = true;
          recognition.stop();
          cleanupMedia();
          options.onPhaseChange("idle");
          options.onFinalTranscript(cleaned);
        }
      };

      recognition.onerror = (event) => {
        clearWatchdog();
        const code = event?.error || "unknown";
        if ((code === "network" || code === "service-not-allowed") && !gotSpeech && activeStream) {
          handedOffToRecorder = true;
          runMediaRecorderFallback(activeStream, code);
          return;
        }
        handledError = true;
        cleanupMedia();
        options.onPhaseChange("idle");
        if (code === "not-allowed") {
          options.onError(
            "Microphone permission denied (not-allowed). Allow mic access in your browser's address bar (or open in a standalone Chrome/Edge tab outside the IDE preview)."
          );
        } else if (code === "no-speech") {
          options.onError(
            "No speech detected (no-speech) — speak closer to your mic or type your command below."
          );
        } else if (code === "audio-capture") {
          options.onError(
            "Audio capture failed (audio-capture) — check your system microphone input."
          );
        } else if (code !== "aborted") {
          options.onError(
            `Voice capture failed (${code}) — check your mic or type your command below.`
          );
        }
      };

      recognition.onend = () => {
        clearWatchdog();
        if (handedOffToRecorder) return;
        cleanupMedia();
        options.onPhaseChange("idle");
        if (latestTranscript && !submitted) {
          submitted = true;
          options.onFinalTranscript(latestTranscript);
        } else if (!latestTranscript && !submitted && !handledError && !cancelled) {
          options.onError(
            "No speech detected (no-speech) — check your mic permissions or type your command below."
          );
        }
      };

      recognition.start();
    } catch (err) {
      if (activeStream) {
        handedOffToRecorder = true;
        runMediaRecorderFallback(activeStream, err instanceof Error ? err.name : "speech-init");
      } else {
        cleanupMedia();
        options.onPhaseChange("idle");
        options.onError(formatMicAccessError(err));
      }
    }
  })();

  return {
    stop: () => {
      if (activeRecorder && activeRecorder.state === "recording") {
        activeRecorder.stop();
        return;
      }
      cancelled = true;
      activeRecognition?.stop();
      cleanupMedia();
      options.onPhaseChange("idle");
    },
  };
}
