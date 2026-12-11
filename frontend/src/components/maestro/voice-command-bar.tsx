"use client";

import React, { useEffect, useRef, useState } from "react";
import { Bot, Mic, MicOff, Send, Sparkles } from "lucide-react";

import { api } from "@/lib/api";
import {
  startDualEngineVoiceCapture,
  type VoiceCaptureHandle,
  type VoiceCapturePhase,
} from "@/lib/voice-capture";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { AICommandResponse } from "@/types/ambient";

const QUICK_PROMPTS = [
  "Activate movie night mode",
  "Turn off living room lights",
  "Run energy optimization audit",
  "Check home safety status",
];

export function VoiceCommandBar({ onExecuted }: { onExecuted?: (res: AICommandResponse) => void }) {
  const [command, setCommand] = useState("");
  const [loading, setLoading] = useState(false);
  const [capturePhase, setCapturePhase] = useState<VoiceCapturePhase>("idle");
  const [lastResult, setLastResult] = useState<AICommandResponse | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const captureRef = useRef<VoiceCaptureHandle | null>(null);

  const listening = capturePhase === "speech_api" || capturePhase === "media_recorder";

  useEffect(() => {
    return () => {
      captureRef.current?.stop();
    };
  }, []);

  const runCommand = async (text: string, mode: "text" | "voice" = "text") => {
    const trimmed = text.trim();
    if (!trimmed) return;
    setLoading(true);
    setErr(null);
    try {
      const res = await api.sendAICommand(trimmed, mode);
      setLastResult(res);
      setCommand("");
      onExecuted?.(res);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Maestro AI command failed");
    } finally {
      setLoading(false);
    }
  };

  const handleVoice = () => {
    if (listening) {
      captureRef.current?.stop();
      return;
    }
    setErr(null);
    captureRef.current = startDualEngineVoiceCapture({
      lang: "en-IN",
      languageHint: "en-IN",
      onPhaseChange: setCapturePhase,
      onInterimTranscript: (txt) => setCommand(txt),
      onFinalTranscript: (txt) => {
        setCommand(txt);
        void runCommand(txt, "voice");
      },
      onError: (msg) => setErr(msg),
    });
  };

  return (
    <Card className="border-indigo-300/20 bg-gradient-to-r from-[#0D101D] via-[#10152B] to-[#131936]">
      <CardContent className="space-y-3 p-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-xs font-semibold text-indigo-300">
            <Sparkles className="h-4 w-4 text-sky-400" />
            Maestro Multi-Agent Command &amp; Voice Interface
          </div>
          {lastResult && (
            <Badge variant="secondary" className="text-[10px]">
              {lastResult.used_llm ? "Cloud LLM" : "Deterministic Fallback"} · {lastResult.latency_ms}ms
            </Badge>
          )}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void runCommand(command, "text");
          }}
          className="flex flex-col gap-2 sm:flex-row"
        >
          <Input
            aria-label="Maestro quick command"
            value={command}
            onChange={(e) => setCommand(e.target.value)}
            placeholder={
              capturePhase === "media_recorder"
                ? "Recording fallback audio... click Mic to stop & send"
                : capturePhase === "transcribing"
                ? "Transcribing recorded audio..."
                : listening
                ? "Listening... speak now"
                : 'Try "Activate movie night mode" or "Turn off kitchen smart plug"...'
            }
            disabled={loading || capturePhase === "transcribing"}
          />
          <div className="flex gap-2">
            <Button
              type="button"
              variant={listening ? "destructive" : "outline"}
              size="icon"
              disabled={capturePhase === "transcribing"}
              onClick={handleVoice}
              title={listening ? "Stop & Send" : "Voice command"}
              aria-label={listening ? "Stop & Send" : "Voice command"}
            >
              {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
            </Button>
            <Button type="submit" disabled={loading || !command.trim()}>
              <Send className="h-4 w-4" />
              {loading ? "Orchestrating..." : "Execute"}
            </Button>
          </div>
        </form>

        <div className="flex flex-wrap gap-1.5">
          {QUICK_PROMPTS.map((qp) => (
            <button
              key={qp}
              type="button"
              onClick={() => void runCommand(qp, "text")}
              disabled={loading}
              className="rounded-full border border-border bg-secondary/50 px-2.5 py-1 text-[11px] text-muted-foreground transition hover:border-primary/50 hover:text-foreground"
            >
              {qp}
            </button>
          ))}
        </div>

        {err && (
          <p role="alert" className="text-xs text-rose-300">
            {err}
          </p>
        )}

        {lastResult && (
          <div className="rounded-lg border border-border/80 bg-background/60 p-3 text-xs">
            <div className="flex items-start gap-2">
              <Bot className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
              <div className="space-y-2">
                <p className="text-foreground">{lastResult.response_text}</p>
                <div className="flex flex-wrap gap-1">
                  {lastResult.agents_invoked.map((ag) => (
                    <Badge key={ag} variant="default" className="text-[10px]">
                      {ag}
                    </Badge>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
