"use client";

import React, { useEffect, useState } from "react";
import { motion } from "framer-motion";
import {
  Camera,
  Fan,
  Lightbulb,
  Lock,
  Minus,
  Plug,
  Plus,
  ShieldAlert,
  Snowflake,
  Thermometer,
  Trash2,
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
  onDelete,
}: {
  device: Device;
  roomName?: string;
  onUpdated?: () => void;
  onDelete?: (device: Device) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const serverBrightness = Number(device.state_payload?.brightness ?? 80);
  const [localBrightness, setLocalBrightness] = useState(serverBrightness);
  const serverPos = Number(device.state_payload?.position ?? 50);
  const [localPosition, setLocalPosition] = useState(serverPos);
  const Icon = ICONS[device.device_type] || Plug;

  useEffect(() => {
    setLocalBrightness(serverBrightness);
  }, [serverBrightness]);

  useEffect(() => {
    setLocalPosition(serverPos);
  }, [serverPos]);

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

  const commitPayload = async (statePayload: Record<string, unknown>, isOn = true) => {
    setBusy(true);
    setErr(null);
    try {
      await api.controlDevice(device.id, {
        is_on: isOn,
        state_payload: statePayload,
        manual_override_minutes: 15,
      });
      onUpdated?.();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to update device parameter");
    } finally {
      setBusy(false);
    }
  };

  const currentTemp = Number(device.state_payload?.target_temp ?? 22);
  const currentMode = String(device.state_payload?.mode ?? "cool");
  const currentSpeed = Number(device.state_payload?.speed ?? 2);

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

            <div className="flex items-center gap-2">
              {onDelete && (
                <button
                  type="button"
                  onClick={() => onDelete(device)}
                  aria-label={`Delete ${device.name}`}
                  title={`Delete ${device.name}`}
                  className="rounded-lg p-1.5 text-slate-400 transition hover:bg-rose-500/15 hover:text-rose-300"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              )}
              <Switch
                checked={device.is_on}
                disabled={busy || !device.is_online}
                onCheckedChange={handleToggle}
                aria-label={`Toggle ${device.name}`}
              />
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge variant={device.is_online ? (device.is_on ? "success" : "secondary") : "destructive"}>
                {!device.is_online ? "Offline" : device.is_on ? "Active" : "Standby"}
              </Badge>
              <Badge variant="secondary">{device.power_watts.toFixed(1)} W</Badge>
              {(device.device_type === "ac" || device.device_type === "thermostat") && (
                <Badge variant="default">{currentTemp}°C · {currentMode}</Badge>
              )}
              {device.device_type === "fan" && (
                <Badge variant="default">Speed {currentSpeed}</Badge>
              )}
            </div>
            <span className="text-[11px] text-muted-foreground">{device.hardware_id}</span>
          </div>

          {device.device_type === "light" && device.is_online && (
            <div className="mt-3 space-y-1">
              <div className="flex justify-between text-[11px] text-muted-foreground">
                <span>Brightness</span>
                <span>{localBrightness}%</span>
              </div>
              <input
                type="range"
                aria-label={`${device.name} brightness`}
                min={10}
                max={100}
                step={5}
                value={localBrightness}
                onChange={(e) => setLocalBrightness(Number(e.target.value))}
                onPointerUp={() => void commitPayload({ brightness: localBrightness })}
                onKeyUp={() => void commitPayload({ brightness: localBrightness })}
                className="h-1.5 w-full cursor-pointer accent-indigo-400"
              />
            </div>
          )}

          {device.device_type === "fan" && device.is_online && (
            <div className="mt-3 flex items-center justify-between gap-2">
              <span className="text-[11px] text-muted-foreground">Fan Speed</span>
              <div className="flex items-center gap-1">
                {[1, 2, 3].map((spd) => (
                  <button
                    key={spd}
                    type="button"
                    disabled={busy}
                    onClick={() => void commitPayload({ speed: spd })}
                    className={`rounded-md px-2.5 py-0.5 text-[11px] font-medium transition ${
                      device.is_on && currentSpeed === spd
                        ? "bg-indigo-500 text-white"
                        : "border border-white/10 bg-white/[0.04] text-slate-300 hover:bg-white/[0.08]"
                    }`}
                  >
                    {spd}
                  </button>
                ))}
              </div>
            </div>
          )}

          {(device.device_type === "ac" || device.device_type === "thermostat") && device.is_online && (
            <div className="mt-3 flex items-center justify-between gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  void commitPayload({
                    target_temp: currentTemp,
                    mode: currentMode === "cool" ? "eco" : "cool",
                  })
                }
                className="rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] capitalize text-slate-200 hover:bg-white/[0.08]"
              >
                Mode: {currentMode}
              </button>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={busy}
                  aria-label={`Decrease ${device.name} temperature`}
                  onClick={() =>
                    void commitPayload({
                      target_temp: Math.max(16, currentTemp - 1),
                      mode: currentMode,
                    })
                  }
                  className="flex h-6 w-6 items-center justify-center rounded-md border border-white/10 bg-white/[0.04] text-slate-200 hover:bg-white/[0.08]"
                >
                  <Minus className="h-3 w-3" />
                </button>
                <span className="min-w-[34px] text-center text-xs font-semibold text-white">
                  {currentTemp}°C
                </span>
                <button
                  type="button"
                  disabled={busy}
                  aria-label={`Increase ${device.name} temperature`}
                  onClick={() =>
                    void commitPayload({
                      target_temp: Math.min(30, currentTemp + 1),
                      mode: currentMode,
                    })
                  }
                  className="flex h-6 w-6 items-center justify-center rounded-md border border-white/10 bg-white/[0.04] text-slate-200 hover:bg-white/[0.08]"
                >
                  <Plus className="h-3 w-3" />
                </button>
              </div>
            </div>
          )}

          {device.device_type === "curtain" && device.is_online && (
            <div className="mt-3 space-y-1">
              <div className="flex justify-between text-[11px] text-muted-foreground">
                <span>Position</span>
                <span>{localPosition}%</span>
              </div>
              <input
                type="range"
                aria-label={`${device.name} position`}
                min={0}
                max={100}
                step={10}
                value={localPosition}
                onChange={(e) => setLocalPosition(Number(e.target.value))}
                onPointerUp={() => void commitPayload({ position: localPosition }, localPosition > 0)}
                onKeyUp={() => void commitPayload({ position: localPosition }, localPosition > 0)}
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
