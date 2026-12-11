"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  Camera,
  ChevronRight,
  ChevronsRight,
  DoorClosed,
  Lightbulb,
  Lock,
  LockOpen,
  ShieldCheck,
  Sparkles,
  Sun,
} from "lucide-react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { api } from "@/lib/api";
import type { Device, SafetyInsights, Sensor } from "@/types/ambient";

export function QuickLockPill({
  devices,
  onUpdated,
}: {
  devices: Device[];
  onUpdated: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [confirmUnlock, setConfirmUnlock] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const lockDev = devices.find((d) => d.device_type === "lock");
  const isLocked = lockDev ? lockDev.is_on : false;

  const toggleLock = async () => {
    if (!lockDev || !lockDev.is_online || busy) return;
    if (isLocked && !confirmUnlock) {
      setConfirmUnlock(true);
      setErr(null);
      setTimeout(() => setConfirmUnlock(false), 5000);
      return;
    }
    setConfirmUnlock(false);
    setBusy(true);
    setErr(null);
    try {
      await api.controlDevice(lockDev.id, {
        is_on: !isLocked,
        state_payload: { locked: !isLocked },
        manual_override_minutes: 15,
      });
      onUpdated();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to control lock");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-1">
      <button
        type="button"
        disabled={!lockDev || !lockDev.is_online || busy}
        onClick={() => void toggleLock()}
        aria-pressed={isLocked}
        aria-label={
          !lockDev
            ? "No lock device configured"
            : confirmUnlock
            ? `Click again to confirm unlocking ${lockDev.name}`
            : `${lockDev.name}: ${isLocked ? "Locked" : "Unlocked"}`
        }
        className={`flex w-full items-center justify-between rounded-2xl border p-2 shadow-lg shadow-black/40 transition disabled:opacity-60 ${
          confirmUnlock
            ? "border-amber-400/60 bg-amber-500/15"
            : "border-indigo-200/10 bg-[#0D101D]/90 hover:border-indigo-400/40"
        }`}
        title={lockDev ? `Toggle ${lockDev.name}` : "No lock device configured"}
      >
        <span
          className={`flex h-9 w-9 items-center justify-center rounded-xl transition ${
            !lockDev
              ? "bg-white/[0.05] text-slate-400"
              : isLocked
              ? "bg-gradient-to-br from-[#5B50F5] to-[#7C5CFF] text-white shadow-md shadow-indigo-500/35"
              : "bg-amber-500/20 text-amber-300"
          }`}
        >
          {isLocked || !lockDev ? <Lock className="h-4 w-4" /> : <LockOpen className="h-4 w-4" />}
        </span>
        <span className="flex items-center gap-1 text-xs font-medium text-slate-300">
          <span>
            {!lockDev
              ? "No Lock"
              : confirmUnlock
              ? "Tap again to unlock"
              : isLocked
              ? "Locked"
              : "Unlocked"}
          </span>
          <ChevronsRight className="h-4 w-4 text-slate-500" />
        </span>
        <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-white/[0.04] text-slate-400">
          {isLocked ? <LockOpen className="h-4 w-4" /> : <Lock className="h-4 w-4" />}
        </span>
      </button>
      {err && <p className="px-1 text-[11px] text-rose-400">{err}</p>}
    </div>
  );
}

export function SecurityStatusCard({
  devices,
  sensors,
  safety,
}: {
  devices: Device[];
  sensors: Sensor[];
  safety: SafetyInsights | null;
}) {
  const lockDev = devices.find((d) => d.device_type === "lock");
  const isLocked = lockDev ? lockDev.is_on : false;
  const activeCameras = devices.filter((d) => d.device_type === "camera" && d.is_online).length;
  const isNominal = !safety || safety.overall_status === "nominal";

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between pb-3">
        <div>
          <CardTitle className="text-sm">Security</CardTitle>
          <CardDescription className={isNominal ? "text-emerald-400" : "text-amber-300"}>
            {isNominal ? "All systems nominal" : `${safety?.alert_count ?? 1} alerts active`}
          </CardDescription>
        </div>
        <Link
          href="/activity"
          className="text-slate-400 transition hover:text-white"
          aria-label="View security alerts"
        >
          <ChevronRight className="h-4 w-4" />
        </Link>
      </CardHeader>
      <CardContent className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        <div className="rounded-xl border border-emerald-500/20 bg-emerald-500/[0.06] p-2.5 text-center">
          <DoorClosed className="mx-auto h-4 w-4 text-emerald-400" />
          <p className="mt-1.5 text-[11px] font-semibold text-white">Front Door</p>
          <p className="text-[10px] text-emerald-300">
            {!lockDev ? "Not Paired" : isLocked ? "Locked" : "Unlocked"}
          </p>
        </div>
        <div className="rounded-xl border border-emerald-500/20 bg-emerald-500/[0.06] p-2.5 text-center">
          <ShieldCheck className="mx-auto h-4 w-4 text-emerald-400" />
          <p className="mt-1.5 text-[11px] font-semibold text-white">Sensors</p>
          <p className="text-[10px] text-emerald-300">{sensors.length} Active</p>
        </div>
        <div className="col-span-2 rounded-xl border border-emerald-500/20 bg-emerald-500/[0.06] p-2.5 text-center sm:col-span-1">
          <Camera className="mx-auto h-4 w-4 text-emerald-400" />
          <p className="mt-1.5 text-[11px] font-semibold text-white">Perimeter</p>
          <p className="text-[10px] text-emerald-300">
            {activeCameras > 0 ? `${activeCameras} Armed` : "0 Cameras"}
          </p>
        </div>
      </CardContent>
    </Card>
  );
}

export function LightsPresetCard({
  devices,
  onUpdated,
}: {
  devices: Device[];
  onUpdated: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const lights = devices.filter((d) => d.device_type === "light" && d.is_online);
  const anyLightOn = lights.some((l) => l.is_on);

  const applyLights = async (isOn: boolean, brightness?: number) => {
    if (lights.length === 0 || busy) return;
    setBusy(true);
    setErr(null);
    try {
      await Promise.all(
        lights.map((light) =>
          api.controlDevice(light.id, {
            is_on: isOn,
            ...(brightness !== undefined ? { state_payload: { brightness } } : {}),
            manual_override_minutes: 15,
          })
        )
      );
      onUpdated();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to update lights");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between pb-3">
        <CardTitle className="text-sm">Lights</CardTitle>
        <Switch
          checked={anyLightOn}
          disabled={lights.length === 0 || busy}
          onCheckedChange={(checked) => void applyLights(checked)}
          aria-label="Toggle all lights"
        />
      </CardHeader>
      <CardContent className="space-y-2">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          <button
            type="button"
            disabled={lights.length === 0 || busy}
            onClick={() => void applyLights(true, 100)}
            className={`rounded-xl p-2.5 text-center transition ${
              anyLightOn
                ? "bg-gradient-to-br from-[#5B50F5] to-[#7C5CFF] text-white shadow-md shadow-indigo-500/30"
                : "border border-white/10 bg-white/[0.03] text-slate-300 hover:bg-white/[0.06]"
            }`}
          >
            <Lightbulb className="mx-auto h-4 w-4" />
            <p className="mt-1.5 text-[11px] font-semibold">All Lights</p>
            <p className="text-[10px] opacity-80">{anyLightOn ? "On" : "Off"}</p>
          </button>

          <button
            type="button"
            disabled={lights.length === 0 || busy}
            onClick={() => void applyLights(true, 70)}
            className="rounded-xl border border-white/10 bg-white/[0.03] p-2.5 text-center transition hover:border-amber-400/35 hover:bg-white/[0.06] disabled:opacity-50"
          >
            <Sun className="mx-auto h-4 w-4 text-amber-400" />
            <p className="mt-1.5 text-[11px] font-semibold text-white">Ambient</p>
            <p className="text-[10px] text-slate-400">70%</p>
          </button>

          <button
            type="button"
            disabled={lights.length === 0 || busy}
            onClick={() => void applyLights(true, 20)}
            className="col-span-2 rounded-xl border border-white/10 bg-white/[0.03] p-2.5 text-center transition hover:border-amber-400/35 hover:bg-white/[0.06] disabled:opacity-50 sm:col-span-1"
          >
            <Sparkles className="mx-auto h-4 w-4 text-amber-400" />
            <p className="mt-1.5 text-[11px] font-semibold text-white">Movie</p>
            <p className="text-[10px] text-slate-400">20%</p>
          </button>
        </div>
        {err && <p className="text-xs text-rose-400">{err}</p>}
      </CardContent>
    </Card>
  );
}
