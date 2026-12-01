"use client";

import React, { useEffect, useRef, useState } from "react";
import { Languages, Mic, Radio, Shield, Square } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api, getStoredToken, VOICE_WS_URL } from "@/lib/api";
import type { VoiceLanguageEntry, VoicePreference, VoiceTranscribeResult } from "@/types/ambient";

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

export function ZivaSpeechPanel() {
  const [prefs, setPrefs] = useState<VoicePreference | null>(null);
  const [languages, setLanguages] = useState<VoiceLanguageEntry[]>([]);
  const [wsOpen, setWsOpen] = useState(false);
  const [recording, setRecording] = useState(false);
  const [sampleInput, setSampleInput] = useState("");
  const [result, setResult] = useState<VoiceTranscribeResult | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Float32Array[]>([]);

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
    const ws = new WebSocket(VOICE_WS_URL, ["ziva.bearer", token]);
    wsRef.current = ws;

    ws.onopen = () => setWsOpen(true);
    ws.onclose = () => setWsOpen(false);
    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data) as { type: string; data: unknown };
        if (msg.type === "final_transcript") {
          setResult(msg.data as VoiceTranscribeResult);
          setErr(null);
        } else if (msg.type === "voice_error") {
          setErr(String((msg.data as { detail?: string })?.detail || "Voice error"));
        }
      } catch {
        // ignore
      }
    };
    return () => ws.close();
  }, []);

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
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(
        JSON.stringify({
          type: "text_utterance",
          text: trimmed,
          language_hint: prefs?.preferred_language || "auto",
        })
      );
      return;
    }
    try {
      const res = await api.transcribeVoice({
        text_hint: trimmed,
        language_hint: prefs?.preferred_language || "auto",
      });
      setResult(res);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Transcription failed");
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
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(
        JSON.stringify({
          type: "audio_chunk",
          audio_base64: wavB64,
          audio_format: "wav",
          sample_rate: sampleRate,
          channels: 1,
          is_final: true,
          language_hint: prefs?.preferred_language || "auto",
        })
      );
    } else {
      const res = await api.transcribeVoice({
        audio_base64: wavB64,
        audio_format: "wav",
        sample_rate: sampleRate,
        language_hint: prefs?.preferred_language || "auto",
      });
      setResult(res);
    }
  };

  return (
    <Card className="border-cyan-500/30">
      <CardHeader className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <CardTitle className="flex items-center gap-2">
            <Radio className="h-4 w-4 text-primary" />
            Ziva Multilingual Speech Infrastructure (Stage 1)
          </CardTitle>
          <CardDescription>
            Authenticated `/ws/voice` stream, VAD, ASR adapter, and Hindi/Marathi/Hinglish normalization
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
                <option value="auto">Auto Detect (hi / mr / en / code-mix)</option>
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
            placeholder='Test utterance: "Hey Ziva, light on kar do" or "झिवा, हॉलमधले दिवे बंद कर"'
          />
          <Button type="submit" disabled={!sampleInput.trim()}>
            Analyze Speech
          </Button>
        </form>

        <div className="flex flex-wrap gap-1.5">
          {[
            "Hey Ziva, light on kar do",
            "अरे ज़ीवा, पंखा बंद कर",
            "झिवा, हॉलमधले दिवे बंद कर",
            "Pankha band kar",
          ].map((ex) => (
            <button
              key={ex}
              type="button"
              onClick={() => {
                setSampleInput(ex);
                void sendUtterance(ex);
              }}
              className="rounded-full border border-border bg-secondary/50 px-2.5 py-1 text-[11px] text-muted-foreground hover:border-primary/50 hover:text-foreground"
            >
              {ex}
            </button>
          ))}
        </div>

        {err && <p className="text-xs text-rose-400">{err}</p>}

        {result && (
          <div className="space-y-2 rounded-lg border border-border bg-background/60 p-3 text-xs">
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge variant="default">Lang: {result.detected_language}</Badge>
              <Badge variant={result.code_switched ? "warning" : "secondary"}>
                {result.code_switched ? "Code-Switched" : result.script_type}
              </Badge>
              <Badge variant={result.wake_word_detected ? "success" : "secondary"}>
                {result.wake_word_detected ? "Wake: Hey Ziva" : "No Wake Prefix"}
              </Badge>
              <Badge variant="secondary">VAD: {result.vad_speech_detected ? "Speech" : "Silence"}</Badge>
              <Badge variant="secondary">ASR: {result.asr_provider}</Badge>
              <span className="text-muted-foreground">{result.latency_ms}ms</span>
            </div>
            <p>
              <strong className="text-muted-foreground">Raw:</strong> {result.raw_transcript || "—"}
            </p>
            <p>
              <strong className="text-muted-foreground">Normalized:</strong>{" "}
              <span className="text-primary">{result.normalized_transcript || "—"}</span>
            </p>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground">
          <Languages className="h-3.5 w-3.5 text-primary" />
          <span>Active Stage 1:</span>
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
