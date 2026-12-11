"use client";

import React, { useEffect, useState } from "react";
import { Activity, Trash2 } from "lucide-react";

import { useAmbient } from "@/components/providers/ambient-provider";
import { TelemetryChart } from "@/components/sensors/telemetry-chart";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";
import type { SensorReading } from "@/types/ambient";

export default function SensorsPage() {
  const { rooms, sensors, refreshAll } = useAmbient();
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [history, setHistory] = useState<SensorReading[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [manualVal, setManualVal] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const [newRoomId, setNewRoomId] = useState<number>(rooms[0]?.id ?? 0);
  const [newName, setNewName] = useState("");
  const [newType, setNewType] = useState("temperature");
  const [newUnit, setNewUnit] = useState("°C");
  const [newHwId, setNewHwId] = useState("");

  useEffect(() => {
    if (rooms.length > 0 && !rooms.some((r) => r.id === newRoomId)) {
      setNewRoomId(rooms[0].id);
    }
  }, [rooms, newRoomId]);

  useEffect(() => {
    if (sensors.length > 0 && (selectedId === null || !sensors.some((s) => s.id === selectedId))) {
      setSelectedId(sensors[0].id);
    }
  }, [sensors, selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    setLoadingHistory(true);
    api
      .getSensorHistory(selectedId, 36)
      .then((rows) => {
        setHistory(rows);
        setErr(null);
      })
      .catch((e) => {
        setErr(e instanceof Error ? e.message : "Failed to load telemetry history");
      })
      .finally(() => setLoadingHistory(false));
  }, [selectedId, sensors]);

  const roomMap = Object.fromEntries(rooms.map((r) => [r.id, r.name]));
  const activeSensor = sensors.find((s) => s.id === selectedId);

  const submitReading = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || manualVal === "") return;
    setBusy(true);
    setErr(null);
    try {
      await api.postSensorReading(selectedId, Number(manualVal));
      setManualVal("");
      await refreshAll();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to submit sensor reading");
    } finally {
      setBusy(false);
    }
  };

  const handleCreateSensor = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newRoomId || !newName.trim() || !newHwId.trim()) return;
    setBusy(true);
    setErr(null);
    try {
      await api.createSensor({
        room_id: newRoomId,
        name: newName.trim(),
        sensor_type: newType,
        unit: newUnit.trim() || "unit",
        hardware_id: newHwId.trim(),
      });
      setNewName("");
      setNewHwId("");
      await refreshAll();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to add sensor");
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteSensor = async (id: number, name: string) => {
    if (typeof window !== "undefined" && !window.confirm(`Delete sensor "${name}"?`)) return;
    setErr(null);
    try {
      await api.deleteSensor(id);
      if (selectedId === id) {
        setSelectedId(null);
        setHistory([]);
      }
      await refreshAll();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to delete sensor");
    }
  };

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Add Environmental Sensor</CardTitle>
          <CardDescription>Attach simulated or ESP32 telemetry sensors to any room</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleCreateSensor} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6">
            <div className="space-y-1">
              <Label htmlFor="sensor-room">Room</Label>
              <select
                id="sensor-room"
                value={newRoomId}
                onChange={(e) => setNewRoomId(Number(e.target.value))}
                className="flex h-10 w-full rounded-lg border border-input bg-background/70 px-3 text-sm"
              >
                {rooms.length === 0 ? (
                  <option value={0}>No rooms yet</option>
                ) : (
                  rooms.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name}
                    </option>
                  ))
                )}
              </select>
            </div>
            <div className="space-y-1">
              <Label htmlFor="sensor-name">Sensor Name</Label>
              <Input
                id="sensor-name"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="Hall Temp"
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="sensor-type">Type</Label>
              <select
                id="sensor-type"
                value={newType}
                onChange={(e) => setNewType(e.target.value)}
                className="flex h-10 w-full rounded-lg border border-input bg-background/70 px-3 text-sm"
              >
                <option value="temperature">Temperature</option>
                <option value="humidity">Humidity</option>
                <option value="motion">Motion</option>
                <option value="occupancy">Occupancy</option>
                <option value="light_lux">Light (lux)</option>
                <option value="power">Power</option>
                <option value="smoke">Smoke</option>
                <option value="gas">Gas</option>
              </select>
            </div>
            <div className="space-y-1">
              <Label htmlFor="sensor-unit">Unit</Label>
              <Input id="sensor-unit" value={newUnit} onChange={(e) => setNewUnit(e.target.value)} placeholder="°C" />
            </div>
            <div className="space-y-1">
              <Label htmlFor="sensor-hw">Hardware ID</Label>
              <Input
                id="sensor-hw"
                value={newHwId}
                onChange={(e) => setNewHwId(e.target.value)}
                placeholder="sim-temp-01"
              />
            </div>
            <div className="flex items-end">
              <Button
                type="submit"
                className="w-full"
                disabled={busy || rooms.length === 0 || !newName.trim() || !newHwId.trim()}
              >
                Add Sensor
              </Button>
            </div>
          </form>
          {err && <p role="alert" className="mt-2 text-xs text-rose-400">{err}</p>}
        </CardContent>
      </Card>

      {sensors.length === 0 ? (
        <Card>
          <CardContent className="p-6 text-center text-xs text-slate-400">
            No telemetry sensors registered yet. Add a sensor above to inspect live readings.
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {sensors.map((sensor) => (
            <Card
              key={sensor.id}
              role="button"
              tabIndex={0}
              aria-pressed={selectedId === sensor.id}
              onClick={() => setSelectedId(sensor.id)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  setSelectedId(sensor.id);
                }
              }}
              className={`cursor-pointer transition hover:border-primary/50 ${
                selectedId === sensor.id ? "border-primary ring-1 ring-primary/40" : ""
              }`}
            >
              <CardContent className="p-4">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="text-sm font-semibold">{sensor.name}</p>
                    <p className="text-xs text-muted-foreground">
                      {roomMap[sensor.room_id]} · {sensor.sensor_type}
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Badge variant={sensor.is_online ? "success" : "destructive"}>
                      {sensor.is_online ? "Live" : "Offline"}
                    </Badge>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      aria-label={`Delete ${sensor.name}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleDeleteSensor(sensor.id, sensor.name);
                      }}
                    >
                      <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                    </Button>
                  </div>
                </div>
                <div className="mt-3 flex items-baseline justify-between">
                  <span className="text-2xl font-bold text-primary">
                    {sensor.current_value} <span className="text-sm font-normal">{sensor.unit}</span>
                  </span>
                  <span className="text-[11px] text-muted-foreground">
                    {new Date(sensor.last_reading_at).toLocaleTimeString()}
                  </span>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {activeSensor && (
        <Card>
          <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <CardTitle className="flex items-center gap-2">
                <Activity className="h-4 w-4 text-primary" />
                {activeSensor.name} Telemetry History
              </CardTitle>
              <CardDescription>
                Hardware ID: {activeSensor.hardware_id} · Current: {activeSensor.current_value}{" "}
                {activeSensor.unit}
              </CardDescription>
            </div>
            <form onSubmit={submitReading} className="flex items-center gap-2">
              <Input
                type="number"
                step="0.1"
                aria-label={`Manual reading for ${activeSensor.name}`}
                value={manualVal}
                onChange={(e) => setManualVal(e.target.value)}
                placeholder={`Inject ${activeSensor.unit}`}
                className="w-36"
              />
              <Button type="submit" size="sm" disabled={busy || manualVal === ""}>
                Post Reading
              </Button>
            </form>
          </CardHeader>
          <CardContent>
            {loadingHistory ? (
              <p className="py-6 text-center text-xs text-muted-foreground">Loading telemetry history...</p>
            ) : (
              <TelemetryChart readings={history} unit={activeSensor.unit} />
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
