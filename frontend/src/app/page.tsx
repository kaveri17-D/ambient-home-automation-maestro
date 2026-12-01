"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { CloudSun, Cpu, ShieldCheck, Zap } from "lucide-react";

import { DeviceCard } from "@/components/devices/device-card";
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
  const activeDevices = devices.filter((d) => d.is_on && d.is_online).length;
  const totalWatts = devices.reduce((acc, d) => acc + (d.is_online ? d.power_watts : 0), 0);
  const activeSensor = sensors.find((s) => s.id === selectedSensorId);

  return (
    <div className="space-y-6">
      {/* KPI Overview */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between pb-2">
            <CardTitle className="text-xs font-medium text-muted-foreground">Active Devices</CardTitle>
            <Cpu className="h-4 w-4 text-primary" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">
              {activeDevices} <span className="text-sm font-normal text-muted-foreground">/ {devices.length}</span>
            </div>
            <p className="mt-1 text-xs text-muted-foreground">Across {rooms.length} smart rooms</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between pb-2">
            <CardTitle className="text-xs font-medium text-muted-foreground">Live Power Load</CardTitle>
            <Zap className="h-4 w-4 text-amber-400" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">{totalWatts.toFixed(1)} W</div>
            <p className="mt-1 text-xs text-muted-foreground">
              Potential savings: {energy?.potential_savings_watts ?? 0} W
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between pb-2">
            <CardTitle className="text-xs font-medium text-muted-foreground">Safety Posture</CardTitle>
            <ShieldCheck className="h-4 w-4 text-emerald-400" />
          </CardHeader>
          <CardContent>
            <div className="flex items-center gap-2">
              <span className="text-2xl font-bold capitalize">
                {safety?.overall_status || "Nominal"}
              </span>
              <Badge
                variant={
                  safety?.overall_status === "critical"
                    ? "destructive"
                    : safety?.overall_status === "warning"
                    ? "warning"
                    : "success"
                }
              >
                {safety?.alert_count ?? 0} alerts
              </Badge>
            </div>
            <p className="mt-1 text-xs text-muted-foreground">Safety Monitoring Agent active</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between pb-2">
            <CardTitle className="text-xs font-medium text-muted-foreground">Outdoor Weather</CardTitle>
            <CloudSun className="h-4 w-4 text-sky-400" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">
              {weather ? `${weather.temperature_c}°C` : "—"}
            </div>
            <p className="mt-1 truncate text-xs text-muted-foreground">
              {weather ? `${weather.condition} · ${weather.humidity_pct}% RH` : "Fetching Weather Agent..."}
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Multi-Agent AI & Voice Bar */}
      <VoiceCommandBar onExecuted={() => void refreshAll()} />

      {/* Live Telemetry & Room Overview */}
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <CardTitle>Live Sensor Telemetry</CardTitle>
              <CardDescription>
                {activeSensor
                  ? `${activeSensor.name} — Current: ${activeSensor.current_value} ${activeSensor.unit}`
                  : "Real-time environmental feed"}
              </CardDescription>
            </div>
            <select
              value={selectedSensorId ?? ""}
              onChange={(e) => setSelectedSensorId(Number(e.target.value))}
              className="rounded-lg border border-border bg-background px-3 py-1.5 text-xs text-foreground"
            >
              {sensors.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} ({s.current_value} {s.unit})
                </option>
              ))}
            </select>
          </CardHeader>
          <CardContent>
            <TelemetryChart readings={chartReadings} unit={activeSensor?.unit || ""} />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Room Ambient Snapshot</CardTitle>
            <CardDescription>Occupancy & thermal targets</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {rooms.map((room) => {
              const tempSensor = sensors.find(
                (s) => s.room_id === room.id && s.sensor_type === "temperature"
              );
              return (
                <div
                  key={room.id}
                  className="flex items-center justify-between rounded-lg border border-border/70 bg-background/50 p-3"
                >
                  <div>
                    <p className="text-sm font-medium">{room.name}</p>
                    <p className="text-xs text-muted-foreground">
                      Target {room.target_temperature}°C
                      {tempSensor ? ` · Now ${tempSensor.current_value}°C` : ""}
                    </p>
                  </div>
                  <Badge variant={room.is_occupied ? "success" : "secondary"}>
                    {room.is_occupied ? "Occupied" : "Vacant"}
                  </Badge>
                </div>
              );
            })}
            <Button asChild variant="outline" size="sm" className="w-full">
              <Link href="/rooms">Manage Rooms</Link>
            </Button>
          </CardContent>
        </Card>
      </div>

      {/* Devices Grid */}
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold">Smart Devices</h2>
          <div className="flex flex-wrap gap-1.5">
            <Button
              size="sm"
              variant={selectedRoomId === "all" ? "default" : "outline"}
              onClick={() => setSelectedRoomId("all")}
            >
              All Rooms
            </Button>
            {rooms.map((room) => (
              <Button
                key={room.id}
                size="sm"
                variant={selectedRoomId === room.id ? "default" : "outline"}
                onClick={() => setSelectedRoomId(room.id)}
              >
                {room.name}
              </Button>
            ))}
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {visibleDevices.map((dev) => (
            <DeviceCard
              key={dev.id}
              device={dev}
              roomName={roomMap[dev.room_id]}
              onUpdated={() => void refreshAll()}
            />
          ))}
        </div>
      </div>

      {/* Recent Automations & Notifications */}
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
              <p className="text-xs text-muted-foreground">No automation executions yet.</p>
            ) : (
              executions.slice(0, 5).map((ex) => (
                <div
                  key={ex.id}
                  className="flex items-center justify-between rounded-lg border border-border/60 bg-background/50 px-3 py-2 text-xs"
                >
                  <div>
                    <span className="font-medium">Rule #{ex.rule_id}</span>
                    <span className="ml-2 text-muted-foreground">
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
              <CardTitle>Notifications & Agent Alerts</CardTitle>
              <CardDescription>Live events from NotificationAgent</CardDescription>
            </div>
            <Button asChild variant="ghost" size="sm">
              <Link href="/activity">View all</Link>
            </Button>
          </CardHeader>
          <CardContent className="space-y-2">
            {notifications.length === 0 ? (
              <p className="text-xs text-muted-foreground">No notifications yet.</p>
            ) : (
              notifications.slice(0, 5).map((n) => (
                <div
                  key={n.id}
                  className="rounded-lg border border-border/60 bg-background/50 px-3 py-2 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold">{n.title}</span>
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
                  <p className="mt-1 text-muted-foreground">{n.message}</p>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
