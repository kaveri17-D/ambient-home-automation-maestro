"use client";

import React, { useEffect, useState } from "react";
import { Brain, Cpu, Languages, RefreshCw, Server, ShieldCheck, Trash2, Users } from "lucide-react";

import { useAmbient } from "@/components/providers/ambient-provider";
import { HardwareIntegrationsPanel } from "@/components/hardware/hardware-integrations-panel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { AIProviderStatusReport, Household, UserMemory, VoicePreference } from "@/types/ambient";

export default function SettingsPage() {
  const { health, user, rooms, wsConnected, refreshAll } = useAmbient();
  const [aiStatus, setAiStatus] = useState<AIProviderStatusReport | null>(null);
  const [loadingAi, setLoadingAi] = useState(true);
  const [aiErr, setAiErr] = useState<string | null>(null);
  const [prefs, setPrefs] = useState<VoicePreference | null>(null);
  const [prefMsg, setPrefMsg] = useState<string | null>(null);
  const [memories, setMemories] = useState<UserMemory[]>([]);
  const [memKey, setMemKey] = useState("");
  const [memContent, setMemContent] = useState("");
  const [memMsg, setMemMsg] = useState<string | null>(null);
  const [households, setHouseholds] = useState<Household[]>([]);
  const [hhName, setHhName] = useState("");
  const [memberEmail, setMemberEmail] = useState("");
  const [memberRole, setMemberRole] = useState<"admin" | "member" | "guest">("member");
  const [hhMsg, setHhMsg] = useState<string | null>(null);

  const loadAiStatus = async () => {
    setLoadingAi(true);
    setAiErr(null);
    try {
      const [status, voicePrefs, memList, hhList] = await Promise.all([
        api.getAIProvidersStatus(),
        api.getVoicePreferences().catch(() => null),
        api.listMemories().catch(() => []),
        api.listHouseholds().catch(() => []),
      ]);
      setAiStatus(status);
      if (voicePrefs) setPrefs(voicePrefs);
      setMemories(memList);
      setHouseholds(hhList);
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
          <CardTitle className="flex items-center gap-2">
            <Brain className="h-4 w-4 text-sky-400" />
            Ziva Long-Term Memories
          </CardTitle>
          <CardDescription>
            Persistent user-isolated preferences, routines &amp; facts injected into Ziva&apos;s AI context
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-xs">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!memKey.trim() || !memContent.trim()) return;
              setMemMsg(null);
              try {
                await api.saveMemory({
                  category: "preference",
                  memory_key: memKey.trim(),
                  content: memContent.trim(),
                });
                setMemKey("");
                setMemContent("");
                setMemories(await api.listMemories());
                setMemMsg("Memory saved.");
              } catch (ex) {
                setMemMsg(ex instanceof Error ? ex.message : "Failed to save memory");
              }
            }}
            className="flex flex-wrap gap-2"
          >
            <Input
              placeholder="Key (e.g. bedroom_fan_speed)"
              value={memKey}
              onChange={(e) => setMemKey(e.target.value)}
              className="w-52"
            />
            <Input
              placeholder="Preference or fact (e.g. Prefer bedroom fan at speed 2)"
              value={memContent}
              onChange={(e) => setMemContent(e.target.value)}
              className="flex-1 min-w-[200px]"
            />
            <Button type="submit" size="sm">
              Save Memory
            </Button>
          </form>
          {memMsg && <p className="text-emerald-400">{memMsg}</p>}
          {memories.length === 0 ? (
            <p className="text-muted-foreground">No saved long-term memories yet.</p>
          ) : (
            <div className="space-y-2">
              {memories.map((m) => (
                <div
                  key={m.id}
                  className="flex items-center justify-between gap-2 rounded-lg border border-border/70 bg-background/40 px-3 py-2"
                >
                  <div>
                    <span className="font-semibold text-foreground">{m.memory_key}</span>{" "}
                    <Badge variant="secondary">{m.category}</Badge>
                    <p className="text-muted-foreground">{m.content}</p>
                  </div>
                  <Button
                    size="icon"
                    variant="ghost"
                    aria-label={`Forget ${m.memory_key}`}
                    onClick={async () => {
                      await api.deleteMemory(m.id);
                      setMemories(await api.listMemories());
                    }}
                  >
                    <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                  </Button>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Users className="h-4 w-4 text-violet-400" />
            Household &amp; Shared Rooms
          </CardTitle>
          <CardDescription>
            Create households, assign member/guest roles, and share rooms safely
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-xs">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!hhName.trim()) return;
              setHhMsg(null);
              try {
                await api.createHousehold(hhName.trim());
                setHhName("");
                setHouseholds(await api.listHouseholds());
                setHhMsg("Household created.");
              } catch (ex) {
                setHhMsg(ex instanceof Error ? ex.message : "Failed to create household");
              }
            }}
            className="flex flex-wrap gap-2"
          >
            <Input
              placeholder="New household name (e.g. Deshmukh Home)"
              value={hhName}
              onChange={(e) => setHhName(e.target.value)}
              className="flex-1 min-w-[200px]"
            />
            <Button type="submit" size="sm">
              Create Household
            </Button>
          </form>
          {hhMsg && <p className="text-emerald-400">{hhMsg}</p>}
          {households.length === 0 ? (
            <p className="text-muted-foreground">No households configured yet.</p>
          ) : (
            <div className="space-y-3">
              {households.map((hh) => (
                <div
                  key={hh.id}
                  className="space-y-2 rounded-lg border border-border/70 bg-background/40 p-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-foreground">{hh.name}</span>
                    <Badge variant="secondary">Role: {hh.my_role}</Badge>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {hh.members.map((mem) => (
                      <Badge key={mem.id} variant="secondary" className="gap-1.5">
                        {mem.email ?? `User #${mem.user_id}`} ({mem.role})
                      </Badge>
                    ))}
                  </div>
                  {(hh.my_role === "owner" || hh.my_role === "admin") && (
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      <Input
                        placeholder="Member email"
                        value={memberEmail}
                        onChange={(e) => setMemberEmail(e.target.value)}
                        className="w-52"
                      />
                      <select
                        value={memberRole}
                        onChange={(e) =>
                          setMemberRole(e.target.value as "admin" | "member" | "guest")
                        }
                        className="h-9 rounded-lg border border-input bg-background/70 px-2 text-xs"
                      >
                        <option value="member">Member (Read + Control)</option>
                        <option value="guest">Guest (Read-only)</option>
                        <option value="admin">Admin</option>
                      </select>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={async () => {
                          if (!memberEmail.trim()) return;
                          try {
                            await api.addHouseholdMember(hh.id, memberEmail.trim(), memberRole);
                            setMemberEmail("");
                            setHouseholds(await api.listHouseholds());
                            setHhMsg("Member added.");
                          } catch (ex) {
                            setHhMsg(ex instanceof Error ? ex.message : "Failed to add member");
                          }
                        }}
                      >
                        Add Member
                      </Button>
                      {rooms.length > 0 && (
                        <select
                          defaultValue=""
                          onChange={async (e) => {
                            if (!e.target.value) return;
                            await api.shareRoomWithHousehold(hh.id, Number(e.target.value));
                            setHouseholds(await api.listHouseholds());
                            setHhMsg("Room shared with household.");
                          }}
                          className="h-9 rounded-lg border border-input bg-background/70 px-2 text-xs"
                        >
                          <option value="">Share a room...</option>
                          {rooms.map((r) => (
                            <option key={r.id} value={String(r.id)}>
                              {r.name}
                            </option>
                          ))}
                        </select>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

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

      <HardwareIntegrationsPanel />
    </div>
  );
}
