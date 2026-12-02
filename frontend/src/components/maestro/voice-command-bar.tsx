"use client";

import React, { useState } from "react";
import { Bot, Mic, MicOff, Send, Sparkles } from "lucide-react";

import { api } from "@/lib/api";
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

interface SpeechRecognitionInstance {
  lang: string;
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

export function VoiceCommandBar({ onExecuted }: { onExecuted?: (res: AICommandResponse) => void }) {
  const [command, setCommand] = useState("");
  const [loading, setLoading] = useState(false);
  const [listening, setListening] = useState(false);
  const [lastResult, setLastResult] = useState<AICommandResponse | null>(null);
  const [err, setErr] = useState<string | null>(null);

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
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionInstance;
      webkitSpeechRecognition?: new () => SpeechRecognitionInstance;
    };
    const Rec = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!Rec) {
      setErr("Browser Speech Recognition unavailable here — type your command instead.");
      return;
    }
    const recognition = new Rec();
    recognition.lang = "en-IN";
    recognition.interimResults = true;
    setErr(null);
    setListening(true);
    let latest = "";
    let submitted = false;
    recognition.onresult = (event) => {
      let combined = "";
      let isFinal = false;
      for (let i = 0; i < event.results.length; i++) {
        combined += event.results[i]?.[0]?.transcript || "";
        if (event.results[i]?.isFinal) isFinal = true;
      }
      latest = combined.trim();
      setCommand(latest);
      if (isFinal && latest && !submitted) {
        submitted = true;
        setListening(false);
        recognition.stop();
        void runCommand(latest, "voice");
      }
    };
    recognition.onerror = (event) => {
      setListening(false);
      if (event?.error === "no-speech") {
        setErr("No speech detected — check your mic permissions or type your command below.");
      } else if (event?.error === "not-allowed") {
        setErr("Microphone permission denied — allow mic access or type your command below.");
      }
    };
    recognition.onend = () => {
      setListening(false);
      if (latest && !submitted) {
        submitted = true;
        void runCommand(latest, "voice");
      } else if (!latest && !submitted) {
        setErr((prev) => prev || "No speech detected — check your mic permissions or type your command below.");
      }
    };
    recognition.start();
  };

  return (
    <Card className="border-indigo-300/20 bg-gradient-to-r from-[#0D101D] via-[#10152B] to-[#131936]">
      <CardContent className="space-y-3 p-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-xs font-semibold text-indigo-300">
            <Sparkles className="h-4 w-4 text-sky-400" />
            Maestro Multi-Agent Command & Voice Interface
          </div>
          {lastResult && (
            <Badge variant="secondary" className="text-[10px]">
              {lastResult.used_llm ? "Gemini 2.5" : "Deterministic Fallback"} · {lastResult.latency_ms}ms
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
            value={command}
            onChange={(e) => setCommand(e.target.value)}
            placeholder='Try "Activate movie night mode" or "Turn off kitchen smart plug"...'
            disabled={loading}
          />
          <div className="flex gap-2">
            <Button
              type="button"
              variant={listening ? "destructive" : "outline"}
              size="icon"
              onClick={handleVoice}
              title="Voice command"
              aria-label="Voice command"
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

        {err && <p className="text-xs text-rose-400">{err}</p>}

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
