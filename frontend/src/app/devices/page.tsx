"use client";

import React, { useEffect, useState } from "react";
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
import type { Device, DeviceEvent } from "@/types/ambient";

const deviceSchema = z.object({
  room_id: z.coerce.number().min(1, "Create a room first"),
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
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    reset,
    setValue,
    watch,
    formState: { errors, isSubmitting },
  } = useForm<DeviceForm>({
    resolver: zodResolver(deviceSchema),
    defaultValues: {
      room_id: rooms[0]?.id ?? 0,
      name: "",
      device_type: "light",
      protocol: "simulator",
      hardware_id: "",
    },
  });

  const currentRoomId = watch("room_id");
  useEffect(() => {
    if (rooms.length > 0 && !rooms.some((r) => r.id === Number(currentRoomId))) {
      setValue("room_id", rooms[0].id);
    }
  }, [rooms, currentRoomId, setValue]);

  const onCreate = async (values: DeviceForm) => {
    setErr(null);
    try {
      await api.createDevice(values);
      reset({
        room_id: values.room_id,
        name: "",
        device_type: "light",
        protocol: "simulator",
        hardware_id: "",
      });
      await refreshAll();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to register device");
    }
  };

  const handleDeleteDevice = async (dev: Device) => {
    if (typeof window !== "undefined" && !window.confirm(`Delete device "${dev.name}"?`)) return;
    setErr(null);
    try {
      await api.deleteDevice(dev.id);
      if (selectedDeviceId === dev.id) {
        setSelectedDeviceId(null);
        setEvents([]);
      }
      await refreshAll();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to delete device");
    }
  };

  const loadHistory = async (deviceId: number) => {
    setSelectedDeviceId(deviceId);
    setLoadingHistory(true);
    setErr(null);
    try {
      const list = await api.getDeviceEvents(deviceId);
      setEvents(list);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to load event history");
      setEvents([]);
    } finally {
      setLoadingHistory(false);
    }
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
              <Label htmlFor="dev-room">Room</Label>
              <select
                id="dev-room"
                {...register("room_id")}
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
              <Label htmlFor="dev-name">Device Name</Label>
              <Input id="dev-name" placeholder="Hallway Light" {...register("name")} />
              {errors.name && <p className="text-xs text-rose-400">{errors.name.message}</p>}
            </div>
            <div className="space-y-1">
              <Label htmlFor="dev-type">Type</Label>
              <select
                id="dev-type"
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
              <Label htmlFor="dev-proto">Protocol</Label>
              <select
                id="dev-proto"
                {...register("protocol")}
                className="flex h-10 w-full rounded-lg border border-input bg-background/70 px-3 text-sm"
              >
                <option value="simulator">Simulator</option>
                <option value="mqtt">MQTT (ESP32)</option>
                <option value="http">HTTP</option>
              </select>
            </div>
            <div className="space-y-1">
              <Label htmlFor="dev-hw">Hardware ID</Label>
              <Input id="dev-hw" placeholder="esp32-hall-01" {...register("hardware_id")} />
              {errors.hardware_id && (
                <p className="text-xs text-rose-400">{errors.hardware_id.message}</p>
              )}
            </div>
            <div className="flex items-end">
              <Button type="submit" className="w-full" disabled={isSubmitting || rooms.length === 0}>
                {isSubmitting ? "Registering..." : "Register"}
              </Button>
            </div>
          </form>
          {rooms.length === 0 && (
            <p className="mt-2 text-xs text-amber-300">Create a room on the Rooms page before registering devices.</p>
          )}
          {err && <p role="alert" className="mt-2 text-xs text-rose-400">{err}</p>}
        </CardContent>
      </Card>

      {devices.length === 0 ? (
        <Card>
          <CardContent className="p-6 text-center text-xs text-slate-400">
            No devices registered yet. Add a simulated device above to get started.
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {devices.map((dev) => (
            <div key={dev.id} className="space-y-2">
              <DeviceCard
                device={dev}
                roomName={roomMap[dev.room_id]}
                onUpdated={() => void refreshAll()}
                onDelete={(d) => void handleDeleteDevice(d)}
              />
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
      )}

      {selectedDeviceId && (
        <Card>
          <CardHeader>
            <CardTitle>
              Event History — {devices.find((d) => d.id === selectedDeviceId)?.name}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {loadingHistory ? (
              <p className="text-xs text-muted-foreground">Loading event history...</p>
            ) : events.length === 0 ? (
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
