"use client";

import React, { useEffect, useState } from "react";
import { Radio, RotateCcw, Wifi, WifiOff } from "lucide-react";

import { useAmbient } from "@/components/providers/ambient-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { api } from "@/lib/api";

export default function SimulatorPage() {
  const { rooms, devices, sensors, simulatorStatus, refreshAll } = useAmbient();
  const [selectedRoomId, setSelectedRoomId] = useState<number>(rooms[0]?.id ?? 0);
  const [overrideValues, setOverrideValues] = useState<Record<number, string>>({});
  const [feedback, setFeedback] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (rooms.length > 0 && !rooms.some((r) => r.id === selectedRoomId)) {
      setSelectedRoomId(rooms[0].id);
    }
  }, [rooms, selectedRoomId]);

  const toggleSim = async (enabled: boolean) => {
    setErr(null);
    try {
      await api.toggleSimulator(enabled);
      await refreshAll();
      setFeedback(enabled ? "IoT Simulator enabled." : "IoT Simulator paused.");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to toggle simulator");
    }
  };

  const triggerEvent = async (eventKind: string) => {
    const targetRoom = selectedRoomId || rooms[0]?.id;
    if (!targetRoom) return;
    setErr(null);
    try {
      await api.triggerSimulatorEvent(targetRoom, eventKind);
      await refreshAll();
      setFeedback(`Triggered simulated event "${eventKind}" in Room #${targetRoom}.`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to trigger simulated event");
    }
  };

  return (
    <div className="space-y-6">
      <Card className="border-primary/30">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
          <div>
            <CardTitle className="flex items-center gap-2">
              <Radio className="h-4 w-4 text-primary" />
              Modular IoT Hardware Simulator
            </CardTitle>
            <CardDescription>
              Separated from production Mosquitto MQTT drivers; emits realistic live telemetry & events
            </CardDescription>
          </div>
          <div className="flex items-center gap-3">
            <Badge variant={simulatorStatus?.enabled ? "success" : "secondary"}>
              {simulatorStatus?.enabled ? "Running" : "Stopped"} · Ticks:{" "}
              {simulatorStatus?.tick_count ?? 0}
            </Badge>
            <Switch
              checked={Boolean(simulatorStatus?.enabled)}
              onCheckedChange={(v) => void toggleSim(v)}
              aria-label="Toggle IoT simulator"
            />
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Select simulator target room"
              value={selectedRoomId || ""}
              onChange={(e) => setSelectedRoomId(Number(e.target.value))}
              className="h-9 rounded-lg border border-border bg-background px-3 text-xs"
            >
              {rooms.length === 0 ? (
                <option value="">No rooms yet</option>
              ) : (
                rooms.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))
              )}
            </select>

            <Button size="sm" variant="outline" disabled={!selectedRoomId} onClick={() => void triggerEvent("motion_detected")}>
              Trigger Motion / Occupancy
            </Button>
            <Button size="sm" variant="outline" disabled={!selectedRoomId} onClick={() => void triggerEvent("room_vacant")}>
              Simulate Room Vacant
            </Button>
            <Button size="sm" variant="outline" disabled={!selectedRoomId} onClick={() => void triggerEvent("high_temp")}>
              Inject High Temp (30.5°C)
            </Button>
            <Button size="sm" variant="outline" disabled={!selectedRoomId} onClick={() => void triggerEvent("dark_room")}>
              Simulate Dark Room (35 lux)
            </Button>
            <Button size="sm" variant="destructive" disabled={!selectedRoomId} onClick={() => void triggerEvent("smoke_alert")}>
              Trigger Smoke Alert (420 ppm)
            </Button>
          </div>

          {feedback && (
            <div className="rounded-lg border border-primary/30 bg-primary/10 px-3 py-2 text-xs text-primary">
              {feedback}
            </div>
          )}
          {err && (
            <div role="alert" className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {err}
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle>Sensor Value Overrides</CardTitle>
              <CardDescription>Pin any sensor to test automation thresholds</CardDescription>
            </div>
            {simulatorStatus && Object.keys(simulatorStatus.active_overrides || {}).length > 0 && (
              <Button
                size="sm"
                variant="outline"
                onClick={async () => {
                  setErr(null);
                  try {
                    await api.clearSimulatorSensorOverride();
                    await refreshAll();
                    setFeedback("Cleared all sensor overrides.");
                  } catch (e) {
                    setErr(e instanceof Error ? e.message : "Failed to clear overrides");
                  }
                }}
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Clear All
              </Button>
            )}
          </CardHeader>
          <CardContent className="space-y-3">
            {sensors.length === 0 ? (
              <p className="text-xs text-muted-foreground">No sensors available to override.</p>
            ) : (
              sensors.map((s) => (
                <div
                  key={s.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/60 bg-background/50 p-3 text-xs"
                >
                  <div>
                    <p className="font-semibold">{s.name}</p>
                    <p className="text-muted-foreground">
                      Current: {s.current_value} {s.unit}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Input
                      type="number"
                      step="0.1"
                      aria-label={`Override value for ${s.name}`}
                      placeholder={String(s.current_value)}
                      value={overrideValues[s.id] ?? ""}
                      onChange={(e) =>
                        setOverrideValues((prev) => ({ ...prev, [s.id]: e.target.value }))
                      }
                      className="h-8 w-24 text-xs"
                    />
                    <Button
                      size="sm"
                      disabled={(overrideValues[s.id] ?? "").trim() === ""}
                      onClick={async () => {
                        const raw = (overrideValues[s.id] ?? "").trim();
                        if (!raw) return;
                        const val = Number(raw);
                        if (Number.isNaN(val)) return;
                        setErr(null);
                        try {
                          await api.overrideSimulatorSensor(s.id, val);
                          await refreshAll();
                          setFeedback(`Overrode ${s.name} to ${val} ${s.unit}`);
                        } catch (e) {
                          setErr(e instanceof Error ? e.message : "Failed to override sensor");
                        }
                      }}
                    >
                      Apply
                    </Button>
                  </div>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Device Connectivity Simulation</CardTitle>
            <CardDescription>Disconnect or restore nodes to test offline fault handling</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {devices.length === 0 ? (
              <p className="text-xs text-muted-foreground">No devices available for connectivity simulation.</p>
            ) : (
              devices.map((d) => (
                <div
                  key={d.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/60 bg-background/50 p-3 text-xs"
                >
                  <div>
                    <p className="font-semibold">{d.name}</p>
                    <p className="text-muted-foreground">{d.hardware_id}</p>
                  </div>
                  <Button
                    size="sm"
                    variant={d.is_online ? "outline" : "default"}
                    onClick={async () => {
                      setErr(null);
                      try {
                        await api.setSimulatorDeviceConnectivity(d.id, !d.is_online);
                        await refreshAll();
                        setFeedback(`${d.name} marked ${!d.is_online ? "online" : "offline"}.`);
                      } catch (e) {
                        setErr(e instanceof Error ? e.message : "Failed to toggle device connectivity");
                      }
                    }}
                  >
                    {d.is_online ? (
                      <>
                        <WifiOff className="h-3.5 w-3.5" />
                        Disconnect
                      </>
                    ) : (
                      <>
                        <Wifi className="h-3.5 w-3.5" />
                        Restore
                      </>
                    )}
                  </Button>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
