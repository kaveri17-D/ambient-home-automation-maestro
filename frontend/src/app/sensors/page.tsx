"use client";

import React, { useEffect, useState } from "react";
import { Activity } from "lucide-react";

import { useAmbient } from "@/components/providers/ambient-provider";
import { TelemetryChart } from "@/components/sensors/telemetry-chart";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { SensorReading } from "@/types/ambient";

export default function SensorsPage() {
  const { rooms, sensors, refreshAll } = useAmbient();
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [history, setHistory] = useState<SensorReading[]>([]);
  const [manualVal, setManualVal] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (sensors.length > 0 && selectedId === null) {
      setSelectedId(sensors[0].id);
    }
  }, [sensors, selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    api.getSensorHistory(selectedId, 36).then(setHistory).catch(() => {});
  }, [selectedId, sensors]);

  const roomMap = Object.fromEntries(rooms.map((r) => [r.id, r.name]));
  const activeSensor = sensors.find((s) => s.id === selectedId);

  const submitReading = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || manualVal === "") return;
    setBusy(true);
    try {
      await api.postSensorReading(selectedId, Number(manualVal));
      setManualVal("");
      await refreshAll();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {sensors.map((sensor) => (
          <Card
            key={sensor.id}
            onClick={() => setSelectedId(sensor.id)}
            className={`cursor-pointer transition hover:border-primary/50 ${
              selectedId === sensor.id ? "border-primary ring-1 ring-primary/40" : ""
            }`}
          >
            <CardContent className="p-4">
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-sm font-semibold">{sensor.name}</p>
                  <p className="text-xs text-muted-foreground">
                    {roomMap[sensor.room_id]} · {sensor.sensor_type}
                  </p>
                </div>
                <Badge variant={sensor.is_online ? "success" : "destructive"}>
                  {sensor.is_online ? "Live" : "Offline"}
                </Badge>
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
            <TelemetryChart readings={history} unit={activeSensor.unit} />
          </CardContent>
        </Card>
      )}
    </div>
  );
}
