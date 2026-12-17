"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  Flame,
  Languages,
  Lightbulb,
  Mic,
  RotateCcw,
  Send,
  Shield,
  Sparkles,
  Square,
  Thermometer,
  Volume2,
} from "lucide-react";

import { useAmbient } from "@/components/providers/ambient-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ZivaOrb } from "@/components/voice-assistant/ziva-orb";
import { api, getStoredToken, getVoiceWsUrl } from "@/lib/api";
import {
  startDualEngineVoiceCapture,
  type VoiceCaptureHandle,
  type VoiceCapturePhase,
} from "@/lib/voice-capture";
import type {
  AIProviderStatusReport,
  VoiceChatResult,
  VoiceLanguageEntry,
  VoicePreference,
} from "@/types/ambient";

const QUICK_CHIPS = [
  { label: "dim living room light to 30%", icon: Lightbulb },
  { label: "एसी 22 डिग्री पर कर दो", icon: Thermometer },
  { label: "सगळे दिवे बंद कर", icon: Sparkles },
  { label: "activate Movie Night mode", icon: Flame },
  { label: "हॉल का तापमान क्या है?", icon: Thermometer },
  { label: "कोणते दिवे चालू आहेत?", icon: Lightbulb },
];

function resolveRecognitionLang(preferred?: string): string {
  if (preferred === "hi-IN") return "hi-IN";
  if (preferred === "mr-IN") return "mr-IN";
  return "en-IN";
}

function speakWithBrowserTts(text: string, language: string): void {
  if (typeof window === "undefined" || !("speechSynthesis" in window) || !text.trim()) {
    return;
  }
  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang =
      language === "hi-IN" || language === "hi-en"
        ? "hi-IN"
        : language === "mr-IN" || language === "mr-en"
        ? "mr-IN"
        : "en-IN";
    window.speechSynthesis.speak(utterance);
  } catch {
    // ignore speechSynthesis errors in muted/headless environments
  }
}

export function ZivaSpeechPanel({ onActionExecuted }: { onActionExecuted?: () => void }) {
  const { user, devices } = useAmbient();
  const [prefs, setPrefs] = useState<VoicePreference | null>(null);
  const [languages, setLanguages] = useState<VoiceLanguageEntry[]>([]);
  const [providerStatus, setProviderStatus] = useState<AIProviderStatusReport | null>(null);
  const [wsState, setWsState] = useState<"connecting" | "ready" | "reconnecting" | "fallback_http">("connecting");
  const wsOpen = wsState === "ready";
  const [sessionUuid, setSessionUuid] = useState<string | null>(null);
  const [capturePhase, setCapturePhase] = useState<VoiceCapturePhase>("idle");
  const [sending, setSending] = useState(false);
  const [pendingQueryText, setPendingQueryText] = useState<string | null>(null);
  const [lastFailedUtterance, setLastFailedUtterance] = useState<string | null>(null);
  const [sampleInput, setSampleInput] = useState("");
  const [turns, setTurns] = useState<VoiceChatResult[]>([]);
  const [err, setErr] = useState<string | null>(null);

  const recording = capturePhase === "speech_api" || capturePhase === "media_recorder";

  const wsRef = useRef<WebSocket | null>(null);
  const wsStateRef = useRef<"connecting" | "ready" | "reconnecting" | "fallback_http">("connecting");
  const wsReadyResolversRef = useRef<Array<(ready: boolean) => void>>([]);
  const sendingViaWsRef = useRef<boolean>(false);
  const inflightTextRef = useRef<{ text: string; clientTurnId: string } | null>(null);
  const sendHttpFallbackRef = useRef<((text: string) => Promise<void>) | null>(null);
  const captureRef = useRef<VoiceCaptureHandle | null>(null);
  const activeAudioRef = useRef<HTMLAudioElement | null>(null);
  const onActionRef = useRef(onActionExecuted);
  useEffect(() => {
    onActionRef.current = onActionExecuted;
  }, [onActionExecuted]);
  const playTtsRef = useRef<
    ((b64: string, mime?: string, fallbackText?: string, fallbackLang?: string) => void) | null
  >(null);
  const storageKey = user ? `ziva_session_${user.id}` : null;

  const stopAllPlayback = () => {
    try {
      activeAudioRef.current?.pause();
      activeAudioRef.current = null;
    } catch {
      // ignore audio stop errors
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // ignore speechSynthesis stop errors
      }
    }
  };

  useEffect(() => {
    if (!user) return;
    Promise.all([
      api.getVoicePreferences(),
      api.getVoiceLanguages(),
      api.getAIProvidersStatus().catch(() => null),
    ])
      .then(([p, langs, pStatus]) => {
        setPrefs(p);
        setLanguages(langs);
        if (pStatus) setProviderStatus(pStatus);
      })
      .catch(() => {});

    if (storageKey && typeof window !== "undefined") {
      const savedSid = window.sessionStorage.getItem(storageKey);
      if (savedSid) {
        setSessionUuid(savedSid);
        api
          .getVoiceSessionTurns(savedSid, 30)
          .then((hist) => {
            if (!Array.isArray(hist) || hist.length === 0) return;
            setTurns(
              hist.map((t, idx) => ({
                session_uuid: savedSid,
                turn_id: t.id || idx + 1,
                user_utterance: t.user_utterance,
                normalized_utterance: t.normalized_utterance,
                detected_language: t.detected_language,
                response_language: t.response_language,
                code_switched: t.code_switched,
                wake_word_detected: t.wake_word_detected,
                intent: t.intent,
                resolved_context: t.resolved_context || {},
                actions_executed: t.actions_executed || [],
                assistant_reply: t.assistant_reply,
                llm_provider: String(t.resolved_context?.provider_used || "history"),
                used_remote_llm: Boolean(t.resolved_context?.used_remote_llm),
                tts_provider: t.tts_provider,
                tts_audio_base64: null,
                tts_mime_type: null,
                audio_retained: false,
                latency_ms: t.latency_ms,
                created_at: t.created_at,
              }))
            );
          })
          .catch(() => {
            window.sessionStorage.removeItem(storageKey);
            setSessionUuid(null);
          });
      }
    }
  }, [user, storageKey]);

  useEffect(() => {
    if (!storageKey || typeof window === "undefined") return;
    if (sessionUuid) {
      window.sessionStorage.setItem(storageKey, sessionUuid);
    } else {
      window.sessionStorage.removeItem(storageKey);
    }
  }, [sessionUuid, storageKey]);

  useEffect(() => {
    if (!user) return;
    const token = getStoredToken();
    if (!token) return;

    let cancelled = false;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let pingTimer: ReturnType<typeof setInterval> | null = null;
    let reconnectAttempt = 0;

    const updateWsState = (next: "connecting" | "ready" | "reconnecting" | "fallback_http") => {
      wsStateRef.current = next;
      setWsState(next);
      if (next === "ready") {
        const resolvers = wsReadyResolversRef.current.splice(0);
        resolvers.forEach((resolve) => resolve(true));
      } else if (next === "fallback_http" || next === "reconnecting") {
        const resolvers = wsReadyResolversRef.current.splice(0);
        resolvers.forEach((resolve) => resolve(false));
      }
    };

    function connect() {
      if (cancelled || !getStoredToken()) return;
      if (wsRef.current && (wsRef.current.readyState === WebSocket.OPEN || wsRef.current.readyState === WebSocket.CONNECTING)) {
        return;
      }
      updateWsState(reconnectAttempt > 0 ? "reconnecting" : "connecting");
      const ws = new WebSocket(getVoiceWsUrl(), ["ziva.bearer", token ?? ""]);
      wsRef.current = ws;

      ws.onopen = () => {
        if (!cancelled) {
          reconnectAttempt = 0;
          if (pingTimer) clearInterval(pingTimer);
          pingTimer = setInterval(() => {
            if (ws.readyState === WebSocket.OPEN) {
              ws.send(JSON.stringify({ type: "ping" }));
            }
          }, 25000);
        }
      };
      ws.onclose = (ev) => {
        if (pingTimer) {
          clearInterval(pingTimer);
          pingTimer = null;
        }
        if (!cancelled) {
          if (sendingViaWsRef.current && inflightTextRef.current) {
            const pending = inflightTextRef.current;
            sendingViaWsRef.current = false;
            inflightTextRef.current = null;
            updateWsState("fallback_http");
            void sendHttpFallbackRef.current?.(pending.text);
          } else {
            updateWsState("reconnecting");
          }
          if (ev.code !== 1008 && getStoredToken()) {
            const delayMs = Math.min(15000, 1000 * 2 ** reconnectAttempt);
            reconnectAttempt += 1;
            reconnectTimer = setTimeout(connect, delayMs);
          }
        }
      };
      ws.onerror = () => {
        ws.close();
      };
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data) as { type: string; data: unknown };
          if (msg.type === "voice_session_ready") {
            updateWsState("ready");
            const payload = msg.data as { session_uuid?: string; reset?: boolean };
            if (payload?.session_uuid) {
              setSessionUuid((prev) =>
                payload.reset ? payload.session_uuid! : prev || payload.session_uuid!
              );
            }
          } else if (msg.type === "voice_reply") {
            sendingViaWsRef.current = false;
            inflightTextRef.current = null;
            const reply = msg.data as VoiceChatResult;
            setSessionUuid(reply.session_uuid);
            setTurns((prev) => [...prev, reply]);
            setSending(false);
            setPendingQueryText(null);
            setLastFailedUtterance(null);
            setErr(null);
            api.getAIProvidersStatus().then(setProviderStatus).catch(() => {});
            if (reply.actions_executed.length > 0) {
              onActionRef.current?.();
            }
            if (reply.tts_audio_base64) {
              playTtsRef.current?.(
                reply.tts_audio_base64,
                reply.tts_mime_type || "audio/wav",
                reply.assistant_reply,
                reply.response_language || reply.detected_language
              );
            }
          } else if (msg.type === "voice_error") {
            sendingViaWsRef.current = false;
            inflightTextRef.current = null;
            setErr(String((msg.data as { detail?: string })?.detail || "Voice error"));
            setPendingQueryText(null);
            setSending(false);
          }
        } catch {
          // ignore
        }
      };
    }

    connect();
    const handleVisibilityOrOnline = () => {
      if (document.visibilityState === "visible" && navigator.onLine) {
        if (!wsRef.current || wsRef.current.readyState === WebSocket.CLOSED) {
          connect();
        }
      }
    };
    document.addEventListener("visibilitychange", handleVisibilityOrOnline);
    window.addEventListener("online", handleVisibilityOrOnline);
    return () => {
      cancelled = true;
      sendingViaWsRef.current = false;
      inflightTextRef.current = null;
      if (pingTimer) clearInterval(pingTimer);
      if (reconnectTimer) clearTimeout(reconnectTimer);
      document.removeEventListener("visibilitychange", handleVisibilityOrOnline);
      window.removeEventListener("online", handleVisibilityOrOnline);
      captureRef.current?.stop();
      wsRef.current?.close();
    };
  }, [user]);

  const playTtsAudio = (b64: string, mime = "audio/wav", fallbackText = "", fallbackLang = "en-IN") => {
    try {
      stopAllPlayback();
      const audio = new Audio(`data:${mime};base64,${b64}`);
      activeAudioRef.current = audio;
      const playPromise = audio.play();
      if (playPromise && typeof playPromise.catch === "function") {
        playPromise.catch(() => {
          if (fallbackText) speakWithBrowserTts(fallbackText, fallbackLang);
        });
      }
    } catch {
      if (fallbackText) speakWithBrowserTts(fallbackText, fallbackLang);
    }
  };
  useEffect(() => {
    playTtsRef.current = playTtsAudio;
  });

  const handlePlayReply = (turn: VoiceChatResult) => {
    if (turn.tts_audio_base64) {
      playTtsAudio(
        turn.tts_audio_base64,
        turn.tts_mime_type || "audio/wav",
        turn.assistant_reply,
        turn.response_language || turn.detected_language
      );
      return;
    }
    speakWithBrowserTts(turn.assistant_reply, turn.response_language || turn.detected_language);
  };

  const updatePref = async (patch: Partial<VoicePreference>) => {
    try {
      const updated = await api.updateVoicePreferences(patch);
      setPrefs(updated);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to save Ziva preferences");
    }
  };

  const waitForWsReady = (timeoutMs = 1500): Promise<boolean> => {
    if (wsStateRef.current === "ready" && wsRef.current?.readyState === WebSocket.OPEN) {
      return Promise.resolve(true);
    }
    if (wsStateRef.current !== "connecting") {
      return Promise.resolve(false);
    }
    return new Promise((resolve) => {
      const timer = setTimeout(() => {
        wsReadyResolversRef.current = wsReadyResolversRef.current.filter((r) => r !== onResolve);
        resolve(wsStateRef.current === "ready" && wsRef.current?.readyState === WebSocket.OPEN);
      }, timeoutMs);
      const onResolve = (ready: boolean) => {
        clearTimeout(timer);
        resolve(ready);
      };
      wsReadyResolversRef.current.push(onResolve);
    });
  };

  const sendViaHttp = async (trimmed: string) => {
    try {
      const res = await api.aiChat({
        session_id: sessionUuid,
        message: trimmed,
        language: prefs?.preferred_language || "auto",
        include_tts: true,
      });
      const mapped: VoiceChatResult = {
        session_uuid: res.session_id,
        turn_id: res.turn_id,
        user_utterance: trimmed,
        normalized_utterance: trimmed,
        detected_language: res.detected_language,
        response_language: res.response_language,
        code_switched: res.code_switched,
        wake_word_detected: false,
        intent: res.intent,
        resolved_context: {},
        actions_executed: res.actions_executed,
        tool_calls: res.tool_calls,
        tool_execution_results: res.tool_execution_results,
        assistant_reply: res.response_text,
        llm_provider: res.provider_used,
        model_used: res.model_used,
        used_remote_llm: res.used_remote_llm,
        clarification_required: res.clarification_required,
        confirmation_required: res.confirmation_required,
        tts_provider: res.tts_provider,
        tts_audio_base64: res.tts_audio_base64,
        tts_mime_type: res.tts_mime_type,
        audio_retained: false,
        latency_ms: res.latency_ms,
        created_at: res.created_at,
      };
      setSessionUuid(mapped.session_uuid);
      setTurns((prev) => [...prev, mapped]);
      setLastFailedUtterance(null);
      api.getAIProvidersStatus().then(setProviderStatus).catch(() => {});
      if (mapped.actions_executed.length > 0) {
        onActionRef.current?.();
      }
      if (mapped.tts_audio_base64) {
        playTtsAudio(mapped.tts_audio_base64, mapped.tts_mime_type || "audio/wav");
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Ziva conversation turn failed");
    } finally {
      setPendingQueryText(null);
      setSending(false);
    }
  };
  useEffect(() => {
    sendHttpFallbackRef.current = sendViaHttp;
  });

  const sendUtterance = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed) {
      setErr("No speech detected — check your mic permissions or type your command below.");
      return;
    }
    setErr(null);
    setLastFailedUtterance(trimmed);
    setPendingQueryText(trimmed);
    setSending(true);
    setSampleInput("");

    const clientTurnId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const wsReady = await waitForWsReady(1500);
    if (wsReady && wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      sendingViaWsRef.current = true;
      inflightTextRef.current = { text: trimmed, clientTurnId };
      wsRef.current.send(
        JSON.stringify({
          type: "chat_utterance",
          client_turn_id: clientTurnId,
          session_uuid: sessionUuid,
          text: trimmed,
          language_hint: prefs?.preferred_language || "auto",
          include_tts: true,
        })
      );
      return;
    }
    sendingViaWsRef.current = false;
    inflightTextRef.current = null;
    if (wsStateRef.current !== "ready") {
      setWsState("fallback_http");
    }
    await sendViaHttp(trimmed);
  };

  const startMicCapture = () => {
    stopAllPlayback();
    setErr(null);
    captureRef.current = startDualEngineVoiceCapture({
      lang: resolveRecognitionLang(prefs?.preferred_language),
      sessionUuid,
      languageHint: prefs?.preferred_language || "auto",
      onPhaseChange: setCapturePhase,
      onInterimTranscript: (txt) => setSampleInput(txt),
      onFinalTranscript: (txt) => {
        setSampleInput(txt);
        void sendUtterance(txt);
      },
      onError: (msg) => setErr(msg),
    });
  };

  const stopMicCapture = () => {
    captureRef.current?.stop();
  };

  const handleNewSession = () => {
    captureRef.current?.stop();
    stopAllPlayback();
    sendingViaWsRef.current = false;
    setSending(false);
    setPendingQueryText(null);
    setLastFailedUtterance(null);
    setTurns([]);
    setErr(null);
    setSessionUuid(null);
    if (storageKey && typeof window !== "undefined") {
      window.sessionStorage.removeItem(storageKey);
    }
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(
        JSON.stringify({
          type: "reset_session",
          session_uuid: sessionUuid,
        })
      );
    }
  };

  const firstName = (user?.full_name || "Maestro").split(" ")[0];

  return (
    <div className="ambient-ai-canvas ambient-starfield relative overflow-hidden rounded-3xl border border-indigo-300/20 p-5 shadow-2xl shadow-black/60 sm:p-7">
      {/* Top Studio Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex items-center gap-2.5 rounded-full border border-white/15 bg-white/[0.06] px-3.5 py-1.5 backdrop-blur-md">
          <ZivaOrb size="sm" active={recording || sending} />
          <span className="text-xs font-semibold text-white">Ziva AI</span>
          <span className="rounded-full bg-indigo-500/25 px-2 py-0.5 text-[10px] font-medium text-indigo-200">
            Stage 6 Hybrid Brain
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={wsOpen ? "success" : "secondary"}>
            {wsState === "ready"
              ? "Voice WS Connected"
              : wsState === "connecting"
                ? "Voice WS Connecting"
                : wsState === "reconnecting"
                  ? "Voice WS Reconnecting"
                  : "HTTP Fallback Active"}
          </Badge>
          {providerStatus && (
            <>
              <Badge
                variant={providerStatus.providers.ollama?.available ? "success" : "secondary"}
                title="Local Open-Weight AI Status"
              >
                Local: {providerStatus.providers.ollama?.available ? providerStatus.local_model || "ollama" : "offline"}
              </Badge>
              <Badge
                variant={providerStatus.providers.gemini?.available ? "success" : "secondary"}
                title="Cloud AI & Free-Tier Daily Budget"
              >
                Cloud: {providerStatus.providers.gemini?.available ? providerStatus.cloud_model || "gemini" : "unkeyed"} ·{" "}
                {providerStatus.usage.remaining_budget_today}/{providerStatus.usage.daily_request_limit}
              </Badge>
            </>
          )}
          <Badge variant={prefs?.store_audio_samples ? "warning" : "default"} className="gap-1">
            <Shield className="h-3 w-3" />
            {prefs?.store_audio_samples ? "Audio Consent Active" : "Zero Audio Stored"}
          </Badge>
          {turns.length > 0 && (
            <Button
              size="sm"
              variant="outline"
              onClick={handleNewSession}
              className="rounded-full border-indigo-300/25 bg-indigo-500/15 text-indigo-100 hover:bg-indigo-500/25"
              title="Reset conversation context"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              New Session
            </Button>
          )}
        </div>
      </div>

      {/* Centered Orb + Gradient Greeting */}
      <div className="mt-6 flex flex-col items-center text-center">
        <ZivaOrb size={turns.length === 0 ? "lg" : "md"} active={recording || sending} />

        <h2 className="mt-5 text-2xl font-bold tracking-tight sm:text-4xl">
          <span className="bg-gradient-to-r from-indigo-300 via-white to-sky-400 bg-clip-text text-transparent">
            Welcome Back {firstName}!
          </span>
        </h2>
        <p className="mt-1.5 max-w-xl text-xs text-slate-300/80 sm:text-sm">
          How can I help your smart home today? Control lights, climate, scenes, rules &amp; sensors in English, Hindi, or Marathi.
        </p>
      </div>

      {/* Language & Operating Mode Controls */}
      {prefs && (
        <div className="mx-auto mt-5 flex max-w-2xl flex-wrap items-center justify-center gap-2.5">
          <select
            aria-label="Preferred Language"
            title={
              languages.length > 0
                ? `Supported: ${languages.map((l) => l.name).join(", ")}`
                : "Preferred Response Language"
            }
            value={prefs.preferred_language}
            onChange={(e) => void updatePref({ preferred_language: e.target.value })}
            className="h-8 rounded-full border border-white/15 bg-black/35 px-3 text-xs text-slate-200 backdrop-blur-md"
          >
            <option value="auto">Language: Auto Detect</option>
            <option value="hi-IN">Hindi (हिन्दी)</option>
            <option value="mr-IN">Marathi (मराठी)</option>
            <option value="en-IN">English (India)</option>
            <option value="hi-en">Hinglish</option>
            <option value="mr-en">Marathi-English</option>
          </select>
          <select
            aria-label="Operating Mode"
            value={prefs.operating_mode}
            onChange={(e) =>
              void updatePref({
                operating_mode: e.target.value as VoicePreference["operating_mode"],
              })
            }
            className="h-8 rounded-full border border-white/15 bg-black/35 px-3 text-xs text-slate-200 backdrop-blur-md"
          >
            <option value="hybrid">Mode: Hybrid</option>
            <option value="local">Mode: Local Only</option>
            <option value="cloud">Mode: Cloud Inference</option>
          </select>
        </div>
      )}

      {/* Active Conversation Turns */}
      {(turns.length > 0 || (sending && pendingQueryText)) && (
        <div className="mx-auto mt-6 max-h-[460px] max-w-3xl space-y-3 overflow-y-auto pr-1 text-xs xl:max-h-[540px]">
          {turns.map((turn, idx) => (
            <div
              key={`${turn.session_uuid}-${turn.turn_id}-${idx}`}
              className="space-y-2.5 rounded-2xl border border-indigo-200/15 bg-[#0A0E1E]/80 p-4 backdrop-blur-xl"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <span className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
                    You
                  </span>
                  <p className="mt-0.5 text-sm font-semibold text-white">{turn.user_utterance}</p>
                </div>
                <div className="flex flex-wrap items-center gap-1">
                  <Badge variant="default">Lang: {turn.detected_language}</Badge>
                  {turn.code_switched && <Badge variant="warning">Code-Switched</Badge>}
                  <Badge variant="secondary">{turn.intent}</Badge>
                  <Badge variant={turn.used_remote_llm || turn.llm_provider.startsWith("ollama:") ? "success" : "secondary"}>
                    {turn.used_remote_llm
                      ? `Cloud · ${turn.llm_provider}`
                      : turn.llm_provider.startsWith("ollama:")
                      ? `Local · ${turn.llm_provider}`
                      : `Rule Fallback · ${turn.llm_provider}`}
                  </Badge>
                  <span className="text-slate-400">{turn.latency_ms}ms</span>
                </div>
              </div>

              {Boolean(turn.resolved_context?.coreference_type) && (
                <p className="text-[11px] text-amber-300">
                  Context Resolved ({String(turn.resolved_context.coreference_type)}):{" "}
                  {String(
                    turn.resolved_context.resolved_device_name ||
                      turn.resolved_context.resolved_room_name ||
                      ""
                  )}
                </p>
              )}

              {Boolean(turn.resolved_context?.scene_name) && (
                <p className="text-[11px] text-sky-300">
                  Scene Activated: {String(turn.resolved_context.scene_name)}
                </p>
              )}

              {(Boolean(turn.confirmation_required) ||
                Boolean(turn.resolved_context?.requires_confirmation) ||
                Boolean(turn.clarification_required) ||
                Boolean(turn.resolved_context?.needs_clarification)) && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-400/25 bg-amber-500/10 px-3 py-1.5 text-[11px] text-amber-200">
                  <span>
                    {turn.confirmation_required || turn.resolved_context?.requires_confirmation
                      ? (() => {
                          const preview = turn.resolved_context?.pending_confirmation_preview as
                            | { devices?: string[]; reason?: string }
                            | undefined;
                          const toolDevice = turn.tool_execution_results
                            ?.find((t) => t.status === "confirmation_required")
                            ?.data?.device_name;
                          const names =
                            preview?.devices?.filter(Boolean).join(", ") ||
                            (typeof toolDevice === "string" ? toolDevice : "");
                          return names
                            ? `Safety Confirmation Required (${names}) before sensitive execution`
                            : "Safety Confirmation Required before sensitive execution";
                        })()
                      : "Clarification requested — specify target room or device"}
                  </span>
                  {Boolean(turn.confirmation_required || turn.resolved_context?.requires_confirmation) &&
                    idx === turns.length - 1 && (
                      <div className="flex items-center gap-1.5">
                        <Button
                          size="sm"
                          variant="default"
                          disabled={sending}
                          onClick={() => void sendUtterance("yes")}
                        >
                          Confirm (Yes)
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={sending}
                          onClick={() => void sendUtterance("no")}
                        >
                          Cancel
                        </Button>
                      </div>
                    )}
                  {Boolean(turn.clarification_required || turn.resolved_context?.needs_clarification) &&
                    idx === turns.length - 1 &&
                    Array.isArray(turn.resolved_context?.candidate_ids) && (
                      <div className="flex flex-wrap items-center gap-1.5">
                        {(turn.resolved_context.candidate_ids as number[]).map((cid) => {
                          const dev = devices.find((d) => d.id === Number(cid));
                          const label = dev ? dev.name : `Device #${cid}`;
                          return (
                            <Button
                              key={cid}
                              size="sm"
                              variant="outline"
                              disabled={sending}
                              onClick={() => void sendUtterance(label)}
                            >
                              {label}
                            </Button>
                          );
                        })}
                      </div>
                    )}
                </div>
              )}

              {Array.isArray(turn.tool_execution_results) && turn.tool_execution_results.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {turn.tool_execution_results.map((tr) => (
                    <Badge
                      key={tr.tool_call_id}
                      variant={tr.status === "ok" ? "secondary" : "warning"}
                      className="text-[10px]"
                    >
                      Tool: {tr.name} ({tr.status})
                    </Badge>
                  ))}
                </div>
              )}

              <div className="rounded-xl border border-white/[0.08] bg-white/[0.04] p-3">
                <div className="mb-1 flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-indigo-300">
                    <ZivaOrb size="sm" />
                    Ziva
                  </span>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => handlePlayReply(turn)}
                    title="Speak Ziva response"
                  >
                    <Volume2 className="h-3.5 w-3.5" />
                    {turn.tts_audio_base64 ? `Play (${turn.tts_provider})` : "Speak"}
                  </Button>
                </div>
                <p className="text-sm leading-relaxed text-slate-100">{turn.assistant_reply}</p>
              </div>

              {turn.actions_executed.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-0.5">
                  {turn.actions_executed.map((act) => {
                    const sp = act.state_payload || {};
                    const params: string[] = [];
                    if (sp.brightness !== undefined) params.push(`Brightness ${sp.brightness}%`);
                    if (sp.target_temp !== undefined) params.push(`${sp.target_temp}°C`);
                    if (sp.speed !== undefined) params.push(`Speed ${sp.speed}`);
                    if (sp.mode !== undefined) params.push(`Mode ${sp.mode}`);
                    const suffix = params.length > 0 ? ` (${params.join(", ")})` : "";
                    return (
                      <Badge key={`${turn.turn_id}-${act.device_id}`} variant="success">
                        {act.device_name} → {act.is_on ? "ON" : "OFF"}
                        {suffix}
                      </Badge>
                    );
                  })}
                </div>
              )}
            </div>
          ))}

          {sending && pendingQueryText && (
            <div className="space-y-2 rounded-2xl border border-indigo-300/20 bg-[#0A0E1E]/80 p-4 backdrop-blur-xl">
              <span className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
                You
              </span>
              <p className="text-sm font-semibold text-white">{pendingQueryText}</p>
              <p className="animate-pulse text-xs text-indigo-300">
                Ziva is thinking &amp; selecting validated tools...
              </p>
            </div>
          )}
        </div>
      )}

      {/* Glassmorphic Prompt Composer */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void sendUtterance(sampleInput);
        }}
        className="mx-auto mt-6 max-w-3xl rounded-2xl border border-indigo-300/20 bg-gradient-to-b from-blue-950/35 to-[#090D1C]/85 p-3.5 shadow-xl shadow-black/50 backdrop-blur-xl"
      >
        <input
          aria-label="Message Ziva AI"
          value={sampleInput}
          onChange={(e) => setSampleInput(e.target.value)}
          placeholder={
            capturePhase === "media_recorder"
              ? "Recording fallback audio... speak now, then click Stop"
              : capturePhase === "transcribing"
              ? "Transcribing recorded audio..."
              : recording
              ? "Listening... speak now"
              : 'Try "Hey Ziva, dim living room light to 30%" or "एसी 22 डिग्री पर कर दो"...'
          }
          disabled={sending || capturePhase === "transcribing"}
          className="w-full bg-transparent px-2 py-1.5 text-sm text-white placeholder:text-slate-400 focus:outline-none disabled:opacity-50"
        />

        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-[11px] text-slate-400">
            <Languages className="h-3.5 w-3.5 text-sky-400" />
            <span>
              {capturePhase === "media_recorder"
                ? "Recording audio fallback (click Stop & Send)..."
                : capturePhase === "transcribing"
                ? "Transcribing recorded audio..."
                : recording
                ? "Listening... Speak now"
                : "Multilingual + Coreference"}
            </span>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              disabled={capturePhase === "transcribing"}
              onClick={recording ? stopMicCapture : startMicCapture}
              title={recording ? "Stop & Send" : "Speak command"}
              aria-label={recording ? "Stop & Send" : "Speak command"}
              className={`flex h-10 w-10 items-center justify-center rounded-full border transition ${
                recording
                  ? "animate-pulse border-rose-400 bg-rose-500 text-white shadow-[0_0_20px_rgba(244,63,94,0.65)]"
                  : "border-indigo-300/25 bg-indigo-500/20 text-indigo-200 shadow-[0_0_16px_rgba(124,92,255,0.28)] hover:bg-indigo-500/35"
              }`}
            >
              {recording ? <Square className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
            </button>

            <button
              type="submit"
              disabled={sending || !sampleInput.trim()}
              aria-label="Send to Ziva"
              title="Send to Ziva"
              className="flex h-10 items-center gap-2 rounded-full bg-gradient-to-r from-[#2563EB] to-[#3B82F6] px-4 text-xs font-semibold text-white shadow-[0_0_18px_rgba(59,130,246,0.45)] transition hover:brightness-110 disabled:opacity-45"
            >
              <Send className="h-3.5 w-3.5" />
              <span>{sending ? "Thinking..." : "Send to Ziva"}</span>
            </button>
          </div>
        </div>
      </form>

      {err && (
        <div
          role="alert"
          className="mx-auto mt-3 flex max-w-3xl flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-500/35 bg-rose-500/10 px-3.5 py-2 text-xs text-rose-200"
        >
          <span>{err}</span>
          {lastFailedUtterance && !sending && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => void sendUtterance(lastFailedUtterance)}
              className="border-rose-400/40 text-rose-100 hover:bg-rose-500/20"
            >
              Retry
            </Button>
          )}
        </div>
      )}

      {/* Quick-Action Category Pills */}
      <div className="mx-auto mt-4 flex max-w-3xl flex-wrap items-center justify-center gap-2">
        {QUICK_CHIPS.map((chip) => {
          const Icon = chip.icon;
          return (
            <button
              key={chip.label}
              type="button"
              disabled={sending}
              onClick={() => void sendUtterance(chip.label)}
              className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.04] px-3 py-1.5 text-[11px] text-slate-200 transition hover:border-indigo-400/50 hover:bg-indigo-500/15 disabled:opacity-50"
            >
              <Icon className="h-3 w-3 text-sky-400" />
              {chip.label}
            </button>
          );
        })}
      </div>

      {/* Active Languages Footer */}
      <div className="mx-auto mt-5 flex max-w-3xl flex-wrap items-center justify-center gap-1.5 text-[11px] text-slate-400">
        <span>Active Languages:</span>
        {languages
          .filter((l) => l.stage1_status === "active")
          .map((l) => (
            <Badge key={l.code} variant="secondary" className="text-[10px]">
              {l.name} ({l.code})
            </Badge>
          ))}
      </div>
    </div>
  );
}
