"use client";

import React, { useEffect, useState } from "react";
import { Bot, ShieldAlert, Zap } from "lucide-react";

import { useAmbient } from "@/components/providers/ambient-provider";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ZivaSpeechPanel } from "@/components/voice-assistant/ziva-speech-panel";
import { api } from "@/lib/api";
import type { AICommandResponse } from "@/types/ambient";

const AGENT_ROSTER = [
  "SupervisorAgent",
  "PlannerAgent",
  "DeviceAgent",
  "WeatherAgent",
  "MemoryAgent",
  "NotificationAgent",
  "EnergyOptimizationAgent",
  "SafetyMonitoringAgent",
];

export default function AIPage() {
  const { energy, safety, weather, refreshAll } = useAmbient();
  const [history, setHistory] = useState<AICommandResponse[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(true);

  const loadHistory = async () => {
    setLoadingHistory(true);
    try {
      const list = await api.listAIHistory();
      setHistory(list);
    } catch {
      // ignore initial history load failure
    } finally {
      setLoadingHistory(false);
    }
  };

  useEffect(() => {
    void loadHistory();
  }, []);

  return (
    <div className="space-y-6">
      <ZivaSpeechPanel
        onActionExecuted={() => {
          void refreshAll();
          void loadHistory();
        }}
      />

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Bot className="h-4 w-4 text-primary" />
            LangGraph Multi-Agent Architecture (8 Documented Agents)
          </CardTitle>
          <CardDescription>
            Gemini &amp; local Qwen3 orchestration with validated device actions &amp; deterministic fallback
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          {AGENT_ROSTER.map((agent) => (
            <Badge key={agent} variant="default">
              {agent}
            </Badge>
          ))}
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Zap className="h-4 w-4 text-amber-400" />
              Energy Optimization Agent
            </CardTitle>
            <CardDescription>
              Active Draw: {energy?.total_power_watts ?? 0} W · Est. Daily:{" "}
              {energy?.estimated_daily_kwh ?? 0} kWh
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            {!energy || energy.recommendations.length === 0 ? (
              <p className="text-xs text-muted-foreground">
                No wasteful idle loads detected right now.
              </p>
            ) : (
              energy.recommendations.map((rec, idx) => (
                <div
                  key={idx}
                  className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs"
                >
                  <p className="font-semibold text-amber-300">
                    {rec.device_name} ({rec.room_name})
                  </p>
                  <p className="mt-1 text-muted-foreground">{rec.action}</p>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 text-emerald-400" />
              Safety Monitoring & Weather Context
            </CardTitle>
            <CardDescription>
              Outdoor: {weather ? `${weather.temperature_c}°C (${weather.condition})` : "—"}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            {!safety || safety.alerts.length === 0 ? (
              <p className="text-xs text-emerald-300">
                All environmental and security checks are nominal.
              </p>
            ) : (
              safety.alerts.map((al, idx) => (
                <div
                  key={idx}
                  className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs"
                >
                  <p className="font-semibold text-rose-300">
                    [{al.severity.toUpperCase()}] {al.room} — {al.source}
                  </p>
                  <p className="mt-1 text-muted-foreground">{al.message}</p>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Maestro Command & Agent Trace History</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {loadingHistory ? (
            <p className="text-xs text-muted-foreground">Loading command history...</p>
          ) : history.length === 0 ? (
            <p className="text-xs text-muted-foreground">Run a natural-language or voice command above.</p>
          ) : (
            history.map((item) => (
              <div
                key={item.id}
                className="space-y-1.5 rounded-lg border border-border/70 bg-background/50 p-3 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-foreground">&ldquo;{item.command_text}&rdquo;</span>
                  <div className="flex items-center gap-1.5">
                    <Badge variant="secondary">{item.intent}</Badge>
                    <Badge variant="default">{item.input_mode}</Badge>
                    <span className="text-muted-foreground">{item.latency_ms}ms</span>
                  </div>
                </div>
                <p className="text-muted-foreground">{item.response_text}</p>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
