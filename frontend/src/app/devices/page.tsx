"use client";

import React, { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { History } from "lucide-react";
import { z } from "zod";

import { DeviceCard } from "@/components/devices/device-card";
import { useAmbient } from "@/components/providers/ambient-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";
import type { DeviceEvent } from "@/types/ambient";

const deviceSchema = z.object({
  room_id: z.coerce.number().min(1),
  name: z.string().min(2, "Device name required"),
  device_type: z.enum(["light", "ac", "fan", "lock", "camera", "plug", "curtain", "thermostat", "alarm"]),
  protocol: z.enum(["simulator", "mqtt", "http"]),
  hardware_id: z.string().min(2, "Hardware ID required"),
});

type DeviceForm = z.infer<typeof deviceSchema>;

export default function DevicesPage() {
  const { rooms, devices, refreshAll } = useAmbient();
  const [selectedDeviceId, setSelectedDeviceId] = useState<number | null>(null);
  const [events, setEvents] = useState<DeviceEvent[]>([]);
  const [err, setErr] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<DeviceForm>({
    resolver: zodResolver(deviceSchema),
    defaultValues: {
      room_id: rooms[0]?.id ?? 1,
      name: "",
      device_type: "light",
      protocol: "simulator",
      hardware_id: "",
    },
  });

  const onCreate = async (values: DeviceForm) => {
    setErr(null);
    try {
      await api.createDevice(values);
      reset();
      await refreshAll();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to register device");
    }
  };

  const loadHistory = async (deviceId: number) => {
    setSelectedDeviceId(deviceId);
    const list = await api.getDeviceEvents(deviceId);
    setEvents(list);
  };

  const roomMap = Object.fromEntries(rooms.map((r) => [r.id, r.name]));

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Register Smart Device</CardTitle>
          <CardDescription>Bind an ESP32 MQTT node or simulated smart appliance</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit(onCreate)} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6">
            <div className="space-y-1">
              <Label>Room</Label>
              <select
                {...register("room_id")}
                className="flex h-10 w-full rounded-lg border border-input bg-background/70 px-3 text-sm"
              >
                {rooms.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <Label>Device Name</Label>
              <Input placeholder="Hallway Light" {...register("name")} />
              {errors.name && <p className="text-xs text-rose-400">{errors.name.message}</p>}
            </div>
            <div className="space-y-1">
              <Label>Type</Label>
              <select
                {...register("device_type")}
                className="flex h-10 w-full rounded-lg border border-input bg-background/70 px-3 text-sm"
              >
                <option value="light">Light</option>
                <option value="ac">AC</option>
                <option value="fan">Fan</option>
                <option value="lock">Lock</option>
                <option value="camera">Camera</option>
                <option value="plug">Smart Plug</option>
                <option value="curtain">Curtain</option>
                <option value="thermostat">Thermostat</option>
                <option value="alarm">Alarm</option>
              </select>
            </div>
            <div className="space-y-1">
              <Label>Protocol</Label>
              <select
                {...register("protocol")}
                className="flex h-10 w-full rounded-lg border border-input bg-background/70 px-3 text-sm"
              >
                <option value="simulator">Simulator</option>
                <option value="mqtt">MQTT (ESP32)</option>
                <option value="http">HTTP</option>
              </select>
            </div>
            <div className="space-y-1">
              <Label>Hardware ID</Label>
              <Input placeholder="esp32-hall-01" {...register("hardware_id")} />
              {errors.hardware_id && (
                <p className="text-xs text-rose-400">{errors.hardware_id.message}</p>
              )}
            </div>
            <div className="flex items-end">
              <Button type="submit" className="w-full" disabled={isSubmitting}>
                Register
              </Button>
            </div>
          </form>
          {err && <p className="mt-2 text-xs text-rose-400">{err}</p>}
        </CardContent>
      </Card>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
        {devices.map((dev) => (
          <div key={dev.id} className="space-y-2">
            <DeviceCard device={dev} roomName={roomMap[dev.room_id]} onUpdated={() => void refreshAll()} />
            <Button
              variant="ghost"
              size="sm"
              className="w-full justify-center text-xs"
              onClick={() => void loadHistory(dev.id)}
            >
              <History className="h-3.5 w-3.5" />
              View Event History
            </Button>
          </div>
        ))}
      </div>

      {selectedDeviceId && (
        <Card>
          <CardHeader>
            <CardTitle>
              Event History — {devices.find((d) => d.id === selectedDeviceId)?.name}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {events.length === 0 ? (
              <p className="text-xs text-muted-foreground">No recorded state transitions yet.</p>
            ) : (
              events.map((ev) => (
                <div
                  key={ev.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/60 bg-background/50 p-2.5 text-xs"
                >
                  <div>
                    <Badge variant="default" className="mr-2">
                      {ev.source}
                    </Badge>
                    <span>
                      {String(ev.previous_state?.is_on)} → {String(ev.new_state?.is_on)}
                    </span>
                  </div>
                  <span className="text-muted-foreground">
                    {new Date(ev.created_at).toLocaleString()}
                  </span>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
