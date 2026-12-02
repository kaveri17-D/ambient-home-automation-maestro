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
import type { VoiceChatResult, VoiceLanguageEntry, VoicePreference } from "@/types/ambient";

function encodeWavFromFloat32(samples: Float32Array, sampleRate: number): string {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  const writeStr = (offset: number, s: string) => {
    for (let i = 0; i < s.length; i++) view.setUint8(offset + i, s.charCodeAt(i));
  };
  writeStr(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, "data");
  view.setUint32(40, samples.length * 2, true);
  let offset = 44;
  for (let i = 0; i < samples.length; i++, offset += 2) {
    const clamped = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
  }
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i++) binary += String.fromCharCode(bytes[i]);
  return btoa(binary);
}

const QUICK_CHIPS = [
  { label: "dim living room light to 30%", icon: Lightbulb },
  { label: "एसी 22 डिग्री पर कर दो", icon: Thermometer },
  { label: "सगळे दिवे बंद कर", icon: Sparkles },
  { label: "activate Movie Night mode", icon: Flame },
  { label: "हॉल का तापमान क्या है?", icon: Thermometer },
  { label: "कोणते दिवे चालू आहेत?", icon: Lightbulb },
];

export function ZivaSpeechPanel({ onActionExecuted }: { onActionExecuted?: () => void }) {
  const { user } = useAmbient();
  const [prefs, setPrefs] = useState<VoicePreference | null>(null);
  const [languages, setLanguages] = useState<VoiceLanguageEntry[]>([]);
  const [wsOpen, setWsOpen] = useState(false);
  const [sessionUuid, setSessionUuid] = useState<string | null>(null);
  const [recording, setRecording] = useState(false);
  const [sending, setSending] = useState(false);
  const [sampleInput, setSampleInput] = useState("");
  const [turns, setTurns] = useState<VoiceChatResult[]>([]);
  const [err, setErr] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Float32Array[]>([]);
  const onActionRef = useRef(onActionExecuted);
  onActionRef.current = onActionExecuted;

  useEffect(() => {
    Promise.all([api.getVoicePreferences(), api.getVoiceLanguages()])
      .then(([p, langs]) => {
        setPrefs(p);
        setLanguages(langs);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) return;

    let cancelled = false;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;

    function connect() {
      if (cancelled) return;
      const ws = new WebSocket(getVoiceWsUrl(), ["ziva.bearer", token ?? ""]);
      wsRef.current = ws;

      ws.onopen = () => {
        if (!cancelled) setWsOpen(true);
      };
      ws.onclose = () => {
        if (!cancelled) {
          setWsOpen(false);
          reconnectTimer = setTimeout(connect, 3000);
        }
      };
      ws.onerror = () => {
        ws.close();
      };
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data) as { type: string; data: unknown };
          if (msg.type === "voice_session_ready") {
            const payload = msg.data as { session_uuid?: string; reset?: boolean };
            if (payload?.session_uuid) {
              setSessionUuid((prev) =>
                payload.reset ? payload.session_uuid! : prev || payload.session_uuid!
              );
            }
          } else if (msg.type === "voice_reply") {
            const reply = msg.data as VoiceChatResult;
            setSessionUuid(reply.session_uuid);
            setTurns((prev) => [...prev, reply]);
            setSending(false);
            setErr(null);
            if (reply.actions_executed.length > 0) {
              onActionRef.current?.();
            }
          } else if (msg.type === "voice_error") {
            setErr(String((msg.data as { detail?: string })?.detail || "Voice error"));
            setSending(false);
          }
        } catch {
          // ignore
        }
      };
    }

    connect();
    return () => {
      cancelled = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      wsRef.current?.close();
    };
  }, []);

  const playTtsAudio = (b64: string, mime = "audio/wav") => {
    try {
      const audio = new Audio(`data:${mime};base64,${b64}`);
      void audio.play();
    } catch {
      // ignore playback restrictions in headless/muted environments
    }
  };

  const updatePref = async (patch: Partial<VoicePreference>) => {
    try {
      const updated = await api.updateVoicePreferences(patch);
      setPrefs(updated);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to save Ziva preferences");
    }
  };

  const sendUtterance = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    setErr(null);
    setSending(true);
    setSampleInput("");

    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(
        JSON.stringify({
          type: "chat_utterance",
          session_uuid: sessionUuid,
          text: trimmed,
          language_hint: prefs?.preferred_language || "auto",
          include_tts: true,
        })
      );
      return;
    }

    try {
      const res = await api.chatVoice({
        session_uuid: sessionUuid,
        text: trimmed,
        language_hint: prefs?.preferred_language || "auto",
        include_tts: true,
      });
      setSessionUuid(res.session_uuid);
      setTurns((prev) => [...prev, res]);
      if (res.actions_executed.length > 0) {
        onActionRef.current?.();
      }
      if (res.tts_audio_base64) {
        playTtsAudio(res.tts_audio_base64, res.tts_mime_type || "audio/wav");
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Ziva voice turn failed");
    } finally {
      setSending(false);
    }
  };

  const startMicCapture = async () => {
    setErr(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setErr("Microphone capture unsupported in this browser. Use text input below.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      const ctx = new AudioContext({ sampleRate: 16000 });
      audioCtxRef.current = ctx;
      const source = ctx.createMediaStreamSource(stream);
      const processor = ctx.createScriptProcessor(4096, 1, 1);
      chunksRef.current = [];
      processor.onaudioprocess = (e) => {
        const input = e.inputBuffer.getChannelData(0);
        chunksRef.current.push(new Float32Array(input));
      };
      source.connect(processor);
      processor.connect(ctx.destination);
      setRecording(true);
    } catch {
      setErr("Microphone permission denied or unavailable. Text chat works as an instant fallback.");
    }
  };

  const stopMicCapture = async () => {
    setRecording(false);
    const sampleRate = audioCtxRef.current?.sampleRate || 16000;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    await audioCtxRef.current?.close();
    const totalLen = chunksRef.current.reduce((acc, c) => acc + c.length, 0);
    const merged = new Float32Array(totalLen);
    let offset = 0;
    for (const chunk of chunksRef.current) {
      merged.set(chunk, offset);
      offset += chunk.length;
    }
    if (merged.length === 0) return;

    const wavB64 = encodeWavFromFloat32(merged, sampleRate);
    setSending(true);
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(
        JSON.stringify({
          type: "chat_utterance",
          session_uuid: sessionUuid,
          audio_base64: wavB64,
          audio_format: "wav",
          sample_rate: sampleRate,
          channels: 1,
          language_hint: prefs?.preferred_language || "auto",
          include_tts: true,
        })
      );
    } else {
      try {
        const res = await api.chatVoice({
          session_uuid: sessionUuid,
          audio_base64: wavB64,
          audio_format: "wav",
          sample_rate: sampleRate,
          language_hint: prefs?.preferred_language || "auto",
          include_tts: true,
        });
        setSessionUuid(res.session_uuid);
        setTurns((prev) => [...prev, res]);
        if (res.actions_executed.length > 0) onActionRef.current?.();
      } catch (e) {
        setErr(e instanceof Error ? e.message : "Audio submission failed");
      } finally {
        setSending(false);
      }
    }
  };

  const handleNewSession = () => {
    const freshUuid =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : `ziva-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
    setTurns([]);
    setErr(null);
    setSessionUuid(freshUuid);
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(
        JSON.stringify({
          type: "reset_session",
          session_uuid: freshUuid,
        })
      );
    }
  };

  const firstName = (user?.full_name || "Maestro").split(" ")[0];

  return (
    <div className="ambient-ai-canvas ambient-starfield relative overflow-hidden rounded-3xl border border-indigo-300/20 p-5 shadow-2xl shadow-black/60 sm:p-7">
      {/* Mockup 1 & 3 Top Studio Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex items-center gap-2.5 rounded-full border border-white/15 bg-white/[0.06] px-3.5 py-1.5 backdrop-blur-md">
          <ZivaOrb size="sm" active={recording || sending} />
          <span className="text-xs font-semibold text-white">Ziva AI</span>
          <span className="rounded-full bg-indigo-500/25 px-2 py-0.5 text-[10px] font-medium text-indigo-200">
            Stage 4
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={wsOpen ? "success" : "secondary"}>
            {wsOpen ? "Voice WS Connected" : "Voice WS Offline"}
          </Badge>
          <Badge variant="default" className="gap-1">
            <Shield className="h-3 w-3" />
            Zero Audio Stored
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

      {/* Centered Orb + Gradient Greeting (Mockup 1 & 3 Hero) */}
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

      {/* Active Conversation Turns (Mockup 3 Frosted Cards) */}
      {turns.length > 0 && (
        <div className="mx-auto mt-6 max-h-96 max-w-3xl space-y-3 overflow-y-auto pr-1 text-xs">
          {turns.map((turn) => (
            <div
              key={turn.turn_id}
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
                  <Badge variant="secondary">{turn.llm_provider}</Badge>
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

              {(Boolean(turn.resolved_context?.requires_confirmation) ||
                Boolean(turn.resolved_context?.needs_clarification)) && (
                <p className="text-[11px] text-amber-300">
                  {turn.resolved_context?.requires_confirmation
                    ? "Guardrail: Confirmation required before executing"
                    : "Clarification needed: specify target room"}
                </p>
              )}

              <div className="rounded-xl border border-white/[0.08] bg-white/[0.04] p-3">
                <div className="mb-1 flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-indigo-300">
                    <ZivaOrb size="sm" />
                    Ziva
                  </span>
                  {turn.tts_audio_base64 && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() =>
                        playTtsAudio(turn.tts_audio_base64!, turn.tts_mime_type || "audio/wav")
                      }
                    >
                      <Volume2 className="h-3.5 w-3.5" />
                      Play ({turn.tts_provider})
                    </Button>
                  )}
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
        </div>
      )}

      {/* Glassmorphic Prompt Composer (Mockup 1) */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void sendUtterance(sampleInput);
        }}
        className="mx-auto mt-6 max-w-3xl rounded-2xl border border-indigo-300/20 bg-gradient-to-b from-blue-950/35 to-[#090D1C]/85 p-3.5 shadow-xl shadow-black/50 backdrop-blur-xl"
      >
        <input
          value={sampleInput}
          onChange={(e) => setSampleInput(e.target.value)}
          placeholder='Try "Hey Ziva, dim living room light to 30%" or "एसी 22 डिग्री पर कर दो"...'
          disabled={sending}
          className="w-full bg-transparent px-2 py-1.5 text-sm text-white placeholder:text-slate-400 focus:outline-none disabled:opacity-50"
        />

        <div className="mt-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-[11px] text-slate-400">
            <Languages className="h-3.5 w-3.5 text-sky-400" />
            <span>Multilingual + Coreference</span>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={recording ? () => void stopMicCapture() : () => void startMicCapture()}
              title={recording ? "Stop & Stream Audio" : "Stream Mic Audio"}
              aria-label={recording ? "Stop & Stream Audio" : "Stream Mic Audio"}
              className={`flex h-10 w-10 items-center justify-center rounded-full border transition ${
                recording
                  ? "border-rose-400 bg-rose-500 text-white shadow-[0_0_20px_rgba(244,63,94,0.6)]"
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

      {err && <p className="mt-3 text-center text-xs text-rose-400">{err}</p>}

      {/* Quick-Action Category Pills (Mockup 1) */}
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
