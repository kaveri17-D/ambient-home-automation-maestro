"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowDownRight, Zap } from "lucide-react";

import { DevicesOverviewTable } from "@/components/dashboard/devices-overview-table";
import { HeroRoomBanner } from "@/components/dashboard/hero-room-banner";
import { IndoorClimateGauge } from "@/components/dashboard/indoor-climate-gauge";
import {
  LightsPresetCard,
  QuickLockPill,
  SecurityStatusCard,
} from "@/components/dashboard/security-and-lights-panel";
import { VoiceCommandBar } from "@/components/maestro/voice-command-bar";
import { useAmbient } from "@/components/providers/ambient-provider";
import { TelemetryChart } from "@/components/sensors/telemetry-chart";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import type { SensorReading } from "@/types/ambient";

export default function DashboardPage() {
  const {
    user,
    rooms,
    devices,
    sensors,
    executions,
    notifications,
    energy,
    safety,
    weather,
    refreshAll,
  } = useAmbient();

  const [selectedRoomId, setSelectedRoomId] = useState<number | "all">("all");
  const [selectedSensorId, setSelectedSensorId] = useState<number | null>(null);
  const [chartReadings, setChartReadings] = useState<SensorReading[]>([]);

  useEffect(() => {
    if (sensors.length > 0 && selectedSensorId === null) {
      const preferred = sensors.find((s) => s.sensor_type === "temperature") || sensors[0];
      setSelectedSensorId(preferred.id);
    }
  }, [sensors, selectedSensorId]);

  useEffect(() => {
    if (!selectedSensorId) return;
    api.getSensorHistory(selectedSensorId, 24).then(setChartReadings).catch(() => {});
  }, [selectedSensorId, sensors]);

  const roomMap = Object.fromEntries(rooms.map((r) => [r.id, r.name]));
  const visibleDevices =
    selectedRoomId === "all" ? devices : devices.filter((d) => d.room_id === selectedRoomId);
  const totalWatts = devices.reduce((acc, d) => acc + (d.is_online ? d.power_watts : 0), 0);
  const activeSensor = sensors.find((s) => s.id === selectedSensorId);

  return (
    <div className="space-y-6">
      {/* Mockup 2 Inspired 2-Pane Hub Grid (Center Hero+Devices + Right Control Stack) */}
      <div className="grid gap-6 md:grid-cols-12">
        {/* Center Column */}
        <div className="space-y-6 md:col-span-7 xl:col-span-8">
          <HeroRoomBanner
            userName={user?.full_name || "Home Owner"}
            rooms={rooms}
            selectedRoomId={selectedRoomId}
            onSelectRoom={setSelectedRoomId}
            sensors={sensors}
            totalWatts={totalWatts}
            dailyKwh={energy?.estimated_daily_kwh}
            safety={safety}
            weather={weather}
          />

          <DevicesOverviewTable
            devices={visibleDevices}
            roomMap={roomMap}
            onUpdated={() => void refreshAll()}
          />

          <VoiceCommandBar onExecuted={() => void refreshAll()} />
        </div>

        {/* Right Telemetry & Quick-Control Stack */}
        <div className="space-y-4 md:col-span-5 xl:col-span-4">
          <QuickLockPill devices={devices} onUpdated={() => void refreshAll()} />

          <IndoorClimateGauge
            devices={devices}
            selectedRoomId={selectedRoomId}
            onUpdated={() => void refreshAll()}
          />

          {/* Energy & Live Telemetry Sparkline Card */}
          <Card>
            <CardHeader className="flex flex-row items-start justify-between gap-2 pb-2">
              <div>
                <CardTitle className="text-sm">Energy &amp; Telemetry</CardTitle>
                <div className="mt-1 flex items-baseline gap-2">
                  <span className="text-2xl font-bold text-white">
                    {energy?.estimated_daily_kwh !== undefined
                      ? `${energy.estimated_daily_kwh.toFixed(1)}`
                      : totalWatts.toFixed(0)}
                  </span>
                  <span className="text-xs text-slate-400">
                    {energy?.estimated_daily_kwh !== undefined ? "kWh/day" : "W live"}
                  </span>
                </div>
                <p className="mt-0.5 flex items-center gap-1 text-[11px] text-emerald-400">
                  <ArrowDownRight className="h-3 w-3" />
                  {totalWatts.toFixed(1)} W draw · {energy?.potential_savings_watts ?? 0} W idle saveable
                </p>
              </div>
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-300">
                <Zap className="h-4 w-4" />
              </div>
            </CardHeader>
            <CardContent className="space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="truncate text-[11px] text-slate-400">
                  {activeSensor
                    ? `${activeSensor.name}: ${activeSensor.current_value} ${activeSensor.unit}`
                    : "Sensor feed"}
                </span>
                <select
                  aria-label="Select telemetry sensor"
                  value={selectedSensorId ?? ""}
                  onChange={(e) => setSelectedSensorId(Number(e.target.value))}
                  className="max-w-[140px] rounded-lg border border-white/10 bg-white/[0.04] px-2 py-1 text-[11px] text-slate-200"
                >
                  {sensors.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>
              <TelemetryChart
                readings={chartReadings}
                unit={activeSensor?.unit || ""}
                color="#6366F1"
                compact
              />
            </CardContent>
          </Card>

          <SecurityStatusCard devices={devices} sensors={sensors} safety={safety} />

          <LightsPresetCard devices={devices} onUpdated={() => void refreshAll()} />
        </div>
      </div>

      {/* Bottom Audit Log & Agent Alerts */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <CardTitle>Recent Automation Executions</CardTitle>
              <CardDescription>Rule engine audit log</CardDescription>
            </div>
            <Button asChild variant="ghost" size="sm">
              <Link href="/automations">View all</Link>
            </Button>
          </CardHeader>
          <CardContent className="space-y-2">
            {executions.length === 0 ? (
              <p className="text-xs text-slate-400">No automation executions yet.</p>
            ) : (
              executions.slice(0, 5).map((ex) => (
                <div
                  key={ex.id}
                  className="flex items-center justify-between rounded-xl border border-white/[0.06] bg-white/[0.02] px-3 py-2 text-xs"
                >
                  <div>
                    <span className="font-medium text-white">Rule #{ex.rule_id}</span>
                    <span className="ml-2 text-slate-400">
                      {new Date(ex.executed_at).toLocaleTimeString()}
                    </span>
                  </div>
                  <Badge variant={ex.status === "executed" ? "success" : "warning"}>
                    {ex.status}
                  </Badge>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <CardTitle>Notifications &amp; Agent Alerts</CardTitle>
              <CardDescription>Live events from NotificationAgent</CardDescription>
            </div>
            <Button asChild variant="ghost" size="sm">
              <Link href="/activity">View all</Link>
            </Button>
          </CardHeader>
          <CardContent className="space-y-2">
            {notifications.length === 0 ? (
              <p className="text-xs text-slate-400">No notifications yet.</p>
            ) : (
              notifications.slice(0, 5).map((n) => (
                <div
                  key={n.id}
                  className="rounded-xl border border-white/[0.06] bg-white/[0.02] px-3 py-2 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-white">{n.title}</span>
                    <Badge
                      variant={
                        n.severity === "critical" || n.severity === "high"
                          ? "destructive"
                          : "secondary"
                      }
                    >
                      {n.source_agent}
                    </Badge>
                  </div>
                  <p className="mt-1 text-slate-400">{n.message}</p>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
