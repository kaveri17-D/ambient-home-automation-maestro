"use client";

import React, { useState } from "react";
import { motion } from "framer-motion";
import {
  Camera,
  Fan,
  Lightbulb,
  Lock,
  Plug,
  ShieldAlert,
  Snowflake,
  Thermometer,
  WifiOff,
} from "lucide-react";

import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import type { Device } from "@/types/ambient";

const ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  light: Lightbulb,
  ac: Snowflake,
  fan: Fan,
  lock: Lock,
  camera: Camera,
  plug: Plug,
  thermostat: Thermometer,
  alarm: ShieldAlert,
};

export function DeviceCard({
  device,
  roomName,
  onUpdated,
}: {
  device: Device;
  roomName?: string;
  onUpdated?: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const Icon = ICONS[device.device_type] || Plug;

  const handleToggle = async (nextOn: boolean) => {
    setBusy(true);
    setErr(null);
    try {
      await api.controlDevice(device.id, { is_on: nextOn, manual_override_minutes: 15 });
      onUpdated?.();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to control device");
    } finally {
      setBusy(false);
    }
  };

  const handleBrightness = async (brightness: number) => {
    setBusy(true);
    setErr(null);
    try {
      await api.controlDevice(device.id, {
        is_on: true,
        state_payload: { brightness },
        manual_override_minutes: 15,
      });
      onUpdated?.();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to update brightness");
    } finally {
      setBusy(false);
    }
  };

  const brightnessVal = Number(device.state_payload?.brightness ?? 80);

  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2 }}>
      <Card className={device.is_on && device.is_online ? "border-indigo-400/35 shadow-indigo-950/30" : ""}>
        <CardContent className="p-4">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3">
              <div
                className={`flex h-10 w-10 items-center justify-center rounded-xl ${
                  !device.is_online
                    ? "bg-rose-500/15 text-rose-400"
                    : device.is_on
                    ? device.device_type === "light"
                      ? "bg-amber-500/15 text-amber-300"
                      : "bg-indigo-500/20 text-indigo-300"
                    : "bg-white/[0.05] text-slate-400"
                }`}
              >
                {device.is_online ? <Icon className="h-5 w-5" /> : <WifiOff className="h-5 w-5" />}
              </div>
              <div>
                <p className="text-sm font-semibold leading-tight">{device.name}</p>
                <p className="text-xs text-muted-foreground">
                  {roomName || `Room #${device.room_id}`} · {device.protocol.toUpperCase()}
                </p>
              </div>
            </div>

            <Switch
              checked={device.is_on}
              disabled={busy || !device.is_online}
              onCheckedChange={handleToggle}
              aria-label={`Toggle ${device.name}`}
            />
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge variant={device.is_online ? (device.is_on ? "success" : "secondary") : "destructive"}>
                {!device.is_online ? "Offline" : device.is_on ? "Active" : "Standby"}
              </Badge>
              <Badge variant="secondary">{device.power_watts.toFixed(1)} W</Badge>
              {device.device_type === "ac" && device.state_payload?.target_temp !== undefined && (
                <Badge variant="default">{String(device.state_payload.target_temp)}°C</Badge>
              )}
              {device.device_type === "fan" && device.state_payload?.speed !== undefined && (
                <Badge variant="default">Speed {String(device.state_payload.speed)}</Badge>
              )}
            </div>
            <span className="text-[11px] text-muted-foreground">{device.hardware_id}</span>
          </div>

          {device.device_type === "light" && device.is_online && (
            <div className="mt-3 space-y-1">
              <div className="flex justify-between text-[11px] text-muted-foreground">
                <span>Brightness</span>
                <span>{brightnessVal}%</span>
              </div>
              <input
                type="range"
                min={10}
                max={100}
                step={5}
                value={brightnessVal}
                disabled={busy}
                onChange={(e) => handleBrightness(Number(e.target.value))}
                className="h-1.5 w-full cursor-pointer accent-indigo-400"
              />
            </div>
          )}

          {err && <p className="mt-2 text-xs text-rose-400">{err}</p>}
        </CardContent>
      </Card>
    </motion.div>
  );
}
