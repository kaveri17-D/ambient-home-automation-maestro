"use client";

import React from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type { SensorReading } from "@/types/ambient";

export function TelemetryChart({
  readings,
  unit,
  color = "#6366F1",
  compact = false,
}: {
  readings: SensorReading[];
  unit: string;
  color?: string;
  compact?: boolean;
}) {
  const chartData = readings.map((r) => ({
    time: new Date(r.recorded_at).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    }),
    value: Number(r.value.toFixed(2)),
  }));

  if (chartData.length === 0) {
    return (
      <div
        className={`flex items-center justify-center text-xs text-slate-400 ${
          compact ? "h-24" : "h-48"
        }`}
      >
        No telemetry readings recorded yet.
      </div>
    );
  }

  const gradId = `ambientAreaGrad-${color.replace(/[^a-zA-Z0-9]/g, "")}-${compact ? "sm" : "lg"}`;

  return (
    <div className={compact ? "h-24 w-full" : "h-56 w-full"}>
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart
          data={chartData}
          margin={compact ? { top: 4, right: 6, left: -24, bottom: 0 } : { top: 8, right: 12, left: -12, bottom: 0 }}
        >
          <defs>
            <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor={color} stopOpacity={0.4} />
              <stop offset="95%" stopColor={color} stopOpacity={0.02} />
            </linearGradient>
          </defs>
          {!compact && <CartesianGrid strokeDasharray="3 3" stroke="rgba(165,180,252,0.08)" />}
          {!compact && <XAxis dataKey="time" tick={{ fontSize: 10, fill: "#94a3b8" }} />}
          <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} />
          <Tooltip
            contentStyle={{
              backgroundColor: "#0D101D",
              borderColor: "rgba(165,180,252,0.18)",
              borderRadius: "10px",
              fontSize: "12px",
              color: "#f8fafc",
            }}
            formatter={(value) => [`${value} ${unit}`, "Reading"]}
          />
          <Area
            type="monotone"
            dataKey="value"
            stroke={color}
            strokeWidth={2}
            fillOpacity={1}
            fill={`url(#${gradId})`}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
