"use client";

import React, { useEffect, useState } from "react";
import { Cpu, Languages, RefreshCw, Server, ShieldCheck } from "lucide-react";

import { useAmbient } from "@/components/providers/ambient-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import type { AIProviderStatusReport, VoicePreference } from "@/types/ambient";

export default function SettingsPage() {
  const { health, user, wsConnected, refreshAll } = useAmbient();
  const [aiStatus, setAiStatus] = useState<AIProviderStatusReport | null>(null);
  const [loadingAi, setLoadingAi] = useState(true);
  const [aiErr, setAiErr] = useState<string | null>(null);
  const [prefs, setPrefs] = useState<VoicePreference | null>(null);
  const [prefMsg, setPrefMsg] = useState<string | null>(null);

  const loadAiStatus = async () => {
    setLoadingAi(true);
    setAiErr(null);
    try {
      const [status, voicePrefs] = await Promise.all([
        api.getAIProvidersStatus(),
        api.getVoicePreferences().catch(() => null),
      ]);
      setAiStatus(status);
      if (voicePrefs) setPrefs(voicePrefs);
    } catch (e) {
      setAiStatus(null);
      setAiErr(e instanceof Error ? e.message : "Failed to load AI provider status");
    } finally {
      setLoadingAi(false);
    }
  };

  useEffect(() => {
    void loadAiStatus();
  }, []);

  const saveVoicePref = async (patch: Partial<VoicePreference>) => {
    setPrefMsg(null);
    try {
      const updated = await api.updateVoicePreferences(patch);
      setPrefs(updated);
      setPrefMsg("Ziva preferences saved.");
    } catch (e) {
      setPrefMsg(e instanceof Error ? e.message : "Failed to update preferences");
    }
  };

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="flex items-center gap-2">
              <Server className="h-4 w-4 text-primary" />
              System Health &amp; Integration Status
            </CardTitle>
            <CardDescription>
              Live FastAPI, PostgreSQL, Redis, Mosquitto MQTT, Simulator &amp; Hybrid AI readiness
            </CardDescription>
          </div>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              void refreshAll();
              void loadAiStatus();
            }}
          >
            <RefreshCw className="h-4 w-4" />
            Refresh
          </Button>
        </CardHeader>
        <CardContent className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {health &&
            Object.entries(health.services).map(([svc, state]) => (
              <div
                key={svc}
                className="flex items-center justify-between rounded-lg border border-border/70 bg-background/50 p-3 text-xs"
              >
                <span className="font-semibold uppercase">{svc}</span>
                <Badge
                  variant={
                    state === "connected" || state === "running" || state === "configured"
                      ? "success"
                      : "warning"
                  }
                >
                  {state}
                </Badge>
              </div>
            ))}
          <div className="flex items-center justify-between rounded-lg border border-border/70 bg-background/50 p-3 text-xs">
            <span className="font-semibold uppercase">WEBSOCKET</span>
            <Badge variant={wsConnected ? "success" : "destructive"}>
              {wsConnected ? "connected" : "disconnected"}
            </Badge>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Cpu className="h-4 w-4 text-primary" />
            Ziva Hybrid AI Providers (Stage 5.1 &amp; Stage 6)
          </CardTitle>
          {aiStatus && (
            <CardDescription>
              Primary: {aiStatus.primary_provider} · Local Model: {aiStatus.local_model || "qwen3:4b"} · Cloud Fallback:{" "}
              {aiStatus.cloud_fallback_enabled ? "enabled" : "local-private"} · Paid Models:{" "}
              {aiStatus.allow_paid_models ? "allowed" : "blocked"}
            </CardDescription>
          )}
        </CardHeader>
        <CardContent className="space-y-4">
          {loadingAi ? (
            <p className="text-xs text-muted-foreground">Checking AI provider readiness...</p>
          ) : aiErr ? (
            <p role="alert" className="text-xs text-rose-400">{aiErr}</p>
          ) : (
            aiStatus && (
              <>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  {Object.entries(aiStatus.providers).map(([name, info]) => (
                    <div
                      key={name}
                      className="space-y-1.5 rounded-lg border border-border/70 bg-background/50 p-3 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold uppercase">{name}</span>
                        <Badge variant={info.available ? "success" : "secondary"}>
                          {info.available ? "available" : "unavailable"}
                        </Badge>
                      </div>
                      <p className="text-muted-foreground">Model: {info.model || "—"}</p>
                      {info.reason && <p className="text-[11px] text-amber-300">{info.reason}</p>}
                    </div>
                  ))}
                </div>
                <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                  <ShieldCheck className="h-4 w-4 text-emerald-400" />
                  <span>
                    Remote Budget Today: {aiStatus.usage.remote_requests_today}/{aiStatus.usage.daily_request_limit} · Last
                    Active Provider: {aiStatus.usage.last_provider || "none"} ({aiStatus.usage.last_model || "—"})
                  </span>
                </div>
              </>
            )
          )}
        </CardContent>
      </Card>

      {prefs && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Languages className="h-4 w-4 text-primary" />
              Ziva Language &amp; Privacy Preferences
            </CardTitle>
            <CardDescription>
              Persisted per-user settings for voice and conversational replies
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1">
                <label htmlFor="pref-lang" className="text-muted-foreground">
                  Preferred Response Language
                </label>
                <select
                  id="pref-lang"
                  value={prefs.preferred_language}
                  onChange={(e) => void saveVoicePref({ preferred_language: e.target.value })}
                  className="flex h-10 w-full rounded-lg border border-input bg-background/70 px-3 text-sm"
                >
                  <option value="auto">Auto Detect</option>
                  <option value="en-IN">English (India)</option>
                  <option value="hi-IN">Hindi (हिन्दी)</option>
                  <option value="mr-IN">Marathi (मराठी)</option>
                  <option value="hi-en">Hinglish</option>
                  <option value="mr-en">Marathi-English</option>
                </select>
              </div>
              <div className="space-y-1">
                <label htmlFor="pref-mode" className="text-muted-foreground">
                  AI Execution Mode
                </label>
                <select
                  id="pref-mode"
                  value={prefs.operating_mode}
                  onChange={(e) =>
                    void saveVoicePref({
                      operating_mode: e.target.value as VoicePreference["operating_mode"],
                    })
                  }
                  className="flex h-10 w-full rounded-lg border border-input bg-background/70 px-3 text-sm"
                >
                  <option value="hybrid">Hybrid (Cloud + Fallback)</option>
                  <option value="cloud">Cloud Inference</option>
                  <option value="local">Local Only</option>
                </select>
              </div>
            </div>
            <p className="text-muted-foreground">
              Audio Retention: <strong>{prefs.store_audio_samples ? "Opted-in" : "Zero Audio Stored (Default)"}</strong>
            </p>
            {prefMsg && <p className="text-emerald-400">{prefMsg}</p>}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Account &amp; ESP32 MQTT Contract</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs text-muted-foreground">
          <p>
            Signed in as <strong className="text-foreground">{user?.full_name}</strong> ({user?.email})
          </p>
          <p>
            ESP32 Command Topic: <code>ambient/devices/&lt;hardware_id&gt;/command</code>
          </p>
          <p>
            ESP32 Telemetry Topic: <code>ambient/sensors/&lt;hardware_id&gt;/telemetry</code>
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
