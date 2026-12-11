"use client";

import React, { useState } from "react";
import {
  Camera,
  Fan,
  LayoutGrid,
  Lightbulb,
  List,
  Lock,
  Plug,
  ShieldAlert,
  Snowflake,
  Thermometer,
} from "lucide-react";

import { DeviceCard } from "@/components/devices/device-card";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { api } from "@/lib/api";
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

export function DevicesOverviewTable({
  devices,
  roomMap,
  onUpdated,
}: {
  devices: Device[];
  roomMap: Record<number, string>;
  onUpdated: () => void;
}) {
  const [viewMode, setViewMode] = useState<"table" | "grid">("table");
  const [busyId, setBusyId] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const activeCount = devices.filter((d) => d.is_on && d.is_online).length;

  const handleToggle = async (dev: Device, nextOn: boolean) => {
    setBusyId(dev.id);
    setErr(null);
    try {
      await api.controlDevice(dev.id, { is_on: nextOn, manual_override_minutes: 15 });
      onUpdated();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to control device");
    } finally {
      setBusyId(null);
    }
  };

  const formatParams = (dev: Device) => {
    const sp = dev.state_payload || {};
    const parts: string[] = [];
    if (sp.brightness !== undefined) parts.push(`${sp.brightness}%`);
    if (sp.target_temp !== undefined) parts.push(`${sp.target_temp}°C`);
    if (sp.speed !== undefined) parts.push(`Speed ${sp.speed}`);
    if (sp.mode !== undefined) parts.push(String(sp.mode));
    return parts.length > 0 ? parts.join(" · ") : "—";
  };

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3 pb-3">
        <div className="flex items-center gap-2.5">
          <CardTitle>Devices Overview</CardTitle>
          <span className="text-xs font-medium text-indigo-400">{activeCount} active</span>
        </div>

        <div className="flex items-center gap-1 rounded-xl border border-white/10 bg-white/[0.03] p-1">
          <button
            type="button"
            onClick={() => setViewMode("table")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium transition ${
              viewMode === "table"
                ? "bg-indigo-500/25 text-white"
                : "text-slate-400 hover:text-white"
            }`}
            title="Table overview"
          >
            <List className="h-3.5 w-3.5" />
            Table
          </button>
          <button
            type="button"
            onClick={() => setViewMode("grid")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium transition ${
              viewMode === "grid"
                ? "bg-indigo-500/25 text-white"
                : "text-slate-400 hover:text-white"
            }`}
            title="Cards & Sliders"
          >
            <LayoutGrid className="h-3.5 w-3.5" />
            Sliders
          </button>
        </div>
      </CardHeader>

      <CardContent>
        {err && <p className="mb-3 text-xs text-rose-400">{err}</p>}

        {devices.length === 0 ? (
          <p className="py-4 text-center text-xs text-slate-400">
            No devices found for this room filter. Add simulated devices on the Devices page.
          </p>
        ) : viewMode === "grid" ? (
          <div className="grid gap-3.5 sm:grid-cols-2">
            {devices.map((dev) => (
              <DeviceCard
                key={dev.id}
                device={dev}
                roomName={roomMap[dev.room_id]}
                onUpdated={onUpdated}
              />
            ))}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-white/[0.07] text-[11px] font-medium text-slate-400">
                  <th className="pb-2.5 pr-3">Device</th>
                  <th className="pb-2.5 pr-3">Status</th>
                  <th className="pb-2.5 pr-3">Power</th>
                  <th className="hidden pb-2.5 pr-3 sm:table-cell">Params</th>
                  <th className="pb-2.5 text-right">Control</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.05]">
                {devices.map((dev) => {
                  const Icon = ICONS[dev.device_type] || Plug;
                  const statusColor = !dev.is_online
                    ? "text-rose-400"
                    : dev.is_on
                    ? dev.device_type === "ac"
                      ? "text-amber-300"
                      : "text-emerald-400"
                    : "text-slate-400";
                  const dotColor = !dev.is_online
                    ? "bg-rose-400"
                    : dev.is_on
                    ? dev.device_type === "ac"
                      ? "bg-amber-400"
                      : "bg-emerald-400"
                    : "bg-slate-500";
                  const statusLabel = !dev.is_online
                    ? "Offline"
                    : dev.is_on
                    ? dev.device_type === "ac"
                      ? "Cooling"
                      : "On"
                    : "Standby";

                  return (
                    <tr key={dev.id} className="group transition-colors hover:bg-white/[0.02]">
                      <td className="py-3 pr-3">
                        <div className="flex items-center gap-2.5">
                          <div
                            className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${
                              dev.is_on && dev.is_online
                                ? dev.device_type === "light"
                                  ? "bg-amber-500/15 text-amber-300"
                                  : "bg-indigo-500/15 text-indigo-300"
                                : "bg-white/[0.05] text-slate-400"
                            }`}
                          >
                            <Icon className="h-4 w-4" />
                          </div>
                          <div>
                            <p className="font-semibold text-white">{dev.name}</p>
                            <p className="text-[11px] text-slate-400">
                              {roomMap[dev.room_id] || `Room #${dev.room_id}`}
                            </p>
                          </div>
                        </div>
                      </td>
                      <td className="py-3 pr-3">
                        <span className={`inline-flex items-center gap-1.5 font-medium ${statusColor}`}>
                          <span className={`h-1.5 w-1.5 rounded-full ${dotColor}`} />
                          {statusLabel}
                        </span>
                      </td>
                      <td className="py-3 pr-3 font-medium text-slate-200">
                        {dev.power_watts.toFixed(1)} W
                      </td>
                      <td className="hidden py-3 pr-3 text-slate-400 sm:table-cell">
                        {formatParams(dev)}
                      </td>
                      <td className="py-3 text-right">
                        <Switch
                          checked={dev.is_on}
                          disabled={busyId === dev.id || !dev.is_online}
                          onCheckedChange={(checked) => void handleToggle(dev, checked)}
                          aria-label={`Toggle ${dev.name}`}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
