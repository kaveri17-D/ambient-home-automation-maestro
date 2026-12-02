"use client";

import React, { useEffect, useRef, useState } from "react";
import { Languages, MessageSquare, Mic, Radio, RotateCcw, Shield, Square, Volume2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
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

export function ZivaSpeechPanel({ onActionExecuted }: { onActionExecuted?: () => void }) {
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
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Conversation turn failed");
    } finally {
      setSending(false);
    }
  };

  const startMicCapture = async () => {
    setErr(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      const ctx = new AudioContext({ sampleRate: 16000 });
      audioCtxRef.current = ctx;
      const source = ctx.createMediaStreamSource(stream);
      const processor = ctx.createScriptProcessor(4096, 1, 1);
      chunksRef.current = [];
      processor.onaudioprocess = (ev) => {
        chunksRef.current.push(new Float32Array(ev.inputBuffer.getChannelData(0)));
      };
      source.connect(processor);
      processor.connect(ctx.destination);
      setRecording(true);
    } catch {
      setErr("Microphone permission denied or unavailable; test with multilingual utterances below.");
    }
  };

  const stopMicCapture = async () => {
    setRecording(false);
    streamRef.current?.getTracks().forEach((t) => t.stop());
    const sampleRate = audioCtxRef.current?.sampleRate || 16000;
    await audioCtxRef.current?.close();
    const totalLen = chunksRef.current.reduce((acc, c) => acc + c.length, 0);
    if (totalLen === 0) return;
    const merged = new Float32Array(totalLen);
    let offset = 0;
    for (const c of chunksRef.current) {
      merged.set(c, offset);
      offset += c.length;
    }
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
        if (res.actions_executed.length > 0) {
          onActionRef.current?.();
        }
      } finally {
        setSending(false);
      }
    }
  };

  return (
    <Card className="border-cyan-500/30">
      <CardHeader className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <CardTitle className="flex items-center gap-2">
            <Radio className="h-4 w-4 text-primary" />
            Ziva Multilingual Voice & Smart Home Tools (Stage 4)
          </CardTitle>
          <CardDescription>
            Granular device params, room/category batches, scenes, sensor queries &amp; safety guardrails
          </CardDescription>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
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
              variant="ghost"
              onClick={() => {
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
              }}
              title="Reset conversation context"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              New Session
            </Button>
          )}
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        {prefs && (
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="space-y-1 text-xs">
              <span className="text-muted-foreground">Preferred Language</span>
              <select
                value={prefs.preferred_language}
                onChange={(e) => void updatePref({ preferred_language: e.target.value })}
                className="flex h-9 w-full rounded-lg border border-input bg-background px-2.5 text-xs"
              >
                <option value="auto">Auto Detect (Mirror User)</option>
                <option value="hi-IN">Hindi (हिन्दी)</option>
                <option value="mr-IN">Marathi (मराठी)</option>
                <option value="en-IN">English (India)</option>
                <option value="hi-en">Hinglish</option>
                <option value="mr-en">Marathi-English</option>
              </select>
            </div>
            <div className="space-y-1 text-xs">
              <span className="text-muted-foreground">Operating Mode</span>
              <select
                value={prefs.operating_mode}
                onChange={(e) =>
                  void updatePref({
                    operating_mode: e.target.value as VoicePreference["operating_mode"],
                  })
                }
                className="flex h-9 w-full rounded-lg border border-input bg-background px-2.5 text-xs"
              >
                <option value="hybrid">Hybrid (Default)</option>
                <option value="local">Local Only</option>
                <option value="cloud">Cloud Inference</option>
              </select>
            </div>
            <div className="flex items-end">
              <Button
                type="button"
                variant={recording ? "destructive" : "outline"}
                className="w-full"
                onClick={recording ? () => void stopMicCapture() : () => void startMicCapture()}
              >
                {recording ? <Square className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
                {recording ? "Stop & Stream Audio" : "Stream Mic Audio"}
              </Button>
            </div>
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void sendUtterance(sampleInput);
          }}
          className="flex flex-col gap-2 sm:flex-row"
        >
          <Input
            value={sampleInput}
            onChange={(e) => setSampleInput(e.target.value)}
            placeholder='Try "Hey Ziva, turn on living room light" then "उसे बंद कर दो"...'
            disabled={sending}
          />
          <Button type="submit" disabled={sending || !sampleInput.trim()}>
            <MessageSquare className="h-4 w-4" />
            {sending ? "Thinking..." : "Send to Ziva"}
          </Button>
        </form>

        <div className="flex flex-wrap gap-1.5">
          {[
            "dim living room light to 30%",
            "एसी 22 डिग्री पर कर दो",
            "सगळे दिवे बंद कर",
            "activate Movie Night mode",
            "हॉल का तापमान क्या है?",
            "कोणते दिवे चालू आहेत?",
          ].map((ex) => (
            <button
              key={ex}
              type="button"
              disabled={sending}
              onClick={() => void sendUtterance(ex)}
              className="rounded-full border border-border bg-secondary/50 px-2.5 py-1 text-[11px] text-muted-foreground hover:border-primary/50 hover:text-foreground"
            >
              {ex}
            </button>
          ))}
        </div>

        {err && <p className="text-xs text-rose-400">{err}</p>}

        {turns.length > 0 && (
          <div className="max-h-80 space-y-2.5 overflow-y-auto rounded-lg border border-border bg-background/50 p-3 text-xs">
            {turns.map((turn) => (
              <div
                key={turn.turn_id}
                className="space-y-1.5 rounded-lg border border-border/70 bg-card/60 p-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-foreground">{turn.user_utterance}</span>
                  <div className="flex flex-wrap items-center gap-1">
                    <Badge variant="default">Lang: {turn.detected_language}</Badge>
                    {turn.code_switched && <Badge variant="warning">Code-Switched</Badge>}
                    <Badge variant="secondary">{turn.intent}</Badge>
                    <Badge variant="secondary">{turn.llm_provider}</Badge>
                    <span className="text-muted-foreground">{turn.latency_ms}ms</span>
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
                  <p className="text-[11px] text-cyan-300">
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

                <div className="flex items-center justify-between gap-2">
                  <p className="text-primary">{turn.assistant_reply}</p>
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

                {turn.actions_executed.length > 0 && (
                  <div className="flex flex-wrap gap-1 pt-1">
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

        <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground">
          <Languages className="h-3.5 w-3.5 text-primary" />
          <span>Active Languages:</span>
          {languages
            .filter((l) => l.stage1_status === "active")
            .map((l) => (
              <Badge key={l.code} variant="secondary" className="text-[10px]">
                {l.name} ({l.code})
              </Badge>
            ))}
        </div>
      </CardContent>
    </Card>
  );
}
