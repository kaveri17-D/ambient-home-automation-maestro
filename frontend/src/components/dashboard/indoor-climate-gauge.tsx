"use client";

import React, { useState } from "react";
import { Fan, Minus, Plus, Snowflake } from "lucide-react";

import { api } from "@/lib/api";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { Device } from "@/types/ambient";

export function IndoorClimateGauge({
  devices,
  selectedRoomId = "all",
  onUpdated,
}: {
  devices: Device[];
  selectedRoomId?: number | "all";
  onUpdated: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const scoped =
    selectedRoomId === "all" ? devices : devices.filter((d) => d.room_id === selectedRoomId);
  const acDevice =
    scoped.find((d) => d.device_type === "ac" || d.device_type === "thermostat") ||
    devices.find((d) => d.device_type === "ac" || d.device_type === "thermostat");
  const fanDevice =
    scoped.find((d) => d.device_type === "fan") || devices.find((d) => d.device_type === "fan");

  const currentTemp = Number(acDevice?.state_payload?.target_temp ?? 22);
  const currentMode = acDevice?.is_on ? String(acDevice?.state_payload?.mode ?? "cool") : "off";
  const currentSpeed = Number(fanDevice?.state_payload?.speed ?? 2);

  const comfortLabel = !acDevice
    ? "No climate unit"
    : !acDevice.is_on
    ? "Standby"
    : currentTemp <= 19
    ? "Crisp Cool"
    : currentTemp <= 24
    ? "Comfortable"
    : "Warm Eco";

  const totalTicks = 28;
  const activeRatio = Math.max(0, Math.min(1, (currentTemp - 16) / 14));
  const activeTicks = Math.round(activeRatio * totalTicks);

  const adjustTemp = async (delta: number) => {
    if (!acDevice || !acDevice.is_online || busy) return;
    const nextTemp = Math.max(16, Math.min(30, currentTemp + delta));
    setBusy(true);
    setErr(null);
    try {
      await api.controlDevice(acDevice.id, {
        is_on: true,
        state_payload: { target_temp: nextTemp, mode: currentMode === "off" ? "cool" : currentMode },
        manual_override_minutes: 15,
      });
      onUpdated();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to adjust temperature");
    } finally {
      setBusy(false);
    }
  };

  const toggleMode = async () => {
    if (!acDevice || !acDevice.is_online || busy) return;
    const nextMode = currentMode === "cool" ? "eco" : "cool";
    setBusy(true);
    setErr(null);
    try {
      await api.controlDevice(acDevice.id, {
        is_on: true,
        state_payload: { target_temp: currentTemp, mode: nextMode },
        manual_override_minutes: 15,
      });
      onUpdated();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to switch mode");
    } finally {
      setBusy(false);
    }
  };

  const cycleFanSpeed = async () => {
    if (!fanDevice || !fanDevice.is_online || busy) return;
    const nextSpeed = currentSpeed >= 3 ? 1 : currentSpeed + 1;
    setBusy(true);
    setErr(null);
    try {
      await api.controlDevice(fanDevice.id, {
        is_on: true,
        state_payload: { speed: nextSpeed },
        manual_override_minutes: 15,
      });
      onUpdated();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to change fan speed");
    } finally {
      setBusy(false);
    }
  };

  const fanLabel = !fanDevice
    ? "None"
    : !fanDevice.is_on
    ? "Off"
    : currentSpeed === 1
    ? "Low"
    : currentSpeed === 2
    ? "Medium"
    : "High";

  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm">Indoor Climate</CardTitle>
        <CardDescription>Current conditions</CardDescription>
      </CardHeader>

      <CardContent className="space-y-4">
        {/* Semi-Circular Segmented Radial Gauge */}
        <div className="relative flex flex-col items-center pt-1">
          <svg viewBox="0 0 220 130" className="h-32 w-52 overflow-visible" aria-hidden="true">
            <defs>
              <linearGradient id="climateArcGrad" x1="0%" y1="100%" x2="100%" y2="0%">
                <stop offset="0%" stopColor="#34D399" />
                <stop offset="50%" stopColor="#38BDF8" />
                <stop offset="100%" stopColor="#6366F1" />
              </linearGradient>
            </defs>

            {/* Outer radial ticks */}
            {Array.from({ length: totalTicks }).map((_, idx) => {
              const angleDeg = 180 - (idx / (totalTicks - 1)) * 180;
              const rad = (angleDeg * Math.PI) / 180;
              const r1 = 84;
              const r2 = 95;
              const x1 = 110 + r1 * Math.cos(rad);
              const y1 = 112 - r1 * Math.sin(rad);
              const x2 = 110 + r2 * Math.cos(rad);
              const y2 = 112 - r2 * Math.sin(rad);
              const lit = idx <= activeTicks;
              return (
                <line
                  key={idx}
                  x1={x1}
                  y1={y1}
                  x2={x2}
                  y2={y2}
                  stroke={lit ? "#6366F1" : "rgba(148,163,184,0.22)"}
                  strokeWidth={2}
                  strokeLinecap="round"
                />
              );
            })}

            {/* Inner background arc */}
            <path
              d="M 38 112 A 72 72 0 0 1 182 112"
              fill="none"
              stroke="rgba(148,163,184,0.16)"
              strokeWidth="7"
              strokeLinecap="round"
            />
            {/* Active gradient arc */}
            <path
              d="M 38 112 A 72 72 0 0 1 182 112"
              fill="none"
              stroke="url(#climateArcGrad)"
              strokeWidth="7"
              strokeLinecap="round"
              strokeDasharray="226.2"
              strokeDashoffset={226.2 * (1 - activeRatio)}
            />
          </svg>

          <div className=" -mt-16 flex flex-col items-center">
            <span className="text-3xl font-bold tracking-tight text-white">{currentTemp}°</span>
            <span className="text-[11px] text-slate-400">{comfortLabel}</span>
            <div className="mt-2 flex items-center gap-5">
              <button
                type="button"
                disabled={!acDevice || !acDevice.is_online || busy}
                onClick={() => void adjustTemp(-1)}
                className="flex h-7 w-7 items-center justify-center rounded-full border border-white/10 bg-white/[0.04] text-slate-300 transition hover:border-indigo-400/50 hover:text-white disabled:opacity-40"
                aria-label="Decrease target temperature"
              >
                <Minus className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                disabled={!acDevice || !acDevice.is_online || busy}
                onClick={() => void adjustTemp(1)}
                className="flex h-7 w-7 items-center justify-center rounded-full border border-white/10 bg-white/[0.04] text-slate-300 transition hover:border-indigo-400/50 hover:text-white disabled:opacity-40"
                aria-label="Increase target temperature"
              >
                <Plus className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>

        {/* Bottom 2 Control Tiles */}
        <div className="grid grid-cols-2 gap-2.5 pt-1">
          <button
            type="button"
            disabled={!acDevice || !acDevice.is_online || busy}
            onClick={() => void toggleMode()}
            className="flex items-center gap-2.5 rounded-xl border border-white/[0.07] bg-white/[0.03] p-2.5 text-left transition hover:border-indigo-400/35 hover:bg-white/[0.06] disabled:opacity-45"
          >
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-300">
              <Snowflake className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <p className="truncate text-xs font-semibold capitalize text-white">{currentMode}</p>
              <p className="text-[10px] text-slate-400">Mode</p>
            </div>
          </button>

          <button
            type="button"
            disabled={!fanDevice || !fanDevice.is_online || busy}
            onClick={() => void cycleFanSpeed()}
            className="flex items-center gap-2.5 rounded-xl border border-white/[0.07] bg-white/[0.03] p-2.5 text-left transition hover:border-indigo-400/35 hover:bg-white/[0.06] disabled:opacity-45"
          >
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-sky-500/15 text-sky-300">
              <Fan className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <p className="truncate text-xs font-semibold text-white">{fanLabel}</p>
              <p className="text-[10px] text-slate-400">Fan speed</p>
            </div>
          </button>
        </div>
        {err && <p className="text-xs text-rose-400">{err}</p>}
      </CardContent>
    </Card>
  );
}
