"use client";

import React from "react";
import { Droplets, Leaf, ShieldCheck, Thermometer, Zap } from "lucide-react";

import type { Room, SafetyInsights, Sensor, WeatherInfo } from "@/types/ambient";

function getGreeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning,";
  if (hour < 17) return "Good afternoon,";
  return "Good evening,";
}

export function HeroRoomBanner({
  userName,
  rooms,
  selectedRoomId,
  onSelectRoom,
  sensors,
  totalWatts,
  dailyKwh,
  safety,
  weather,
}: {
  userName: string;
  rooms: Room[];
  selectedRoomId: number | "all";
  onSelectRoom: (id: number | "all") => void;
  sensors: Sensor[];
  totalWatts: number;
  dailyKwh?: number;
  safety: SafetyInsights | null;
  weather: WeatherInfo | null;
}) {
  const activeRoom =
    selectedRoomId === "all"
      ? rooms[0]
      : rooms.find((r) => r.id === selectedRoomId) || rooms[0];

  const roomTempSensor = sensors.find(
    (s) => s.sensor_type === "temperature" && (!activeRoom || s.room_id === activeRoom.id)
  );
  const humiditySensor = sensors.find((s) => s.sensor_type === "humidity");

  const tempDisplay = roomTempSensor
    ? `${roomTempSensor.current_value.toFixed(1)}°C`
    : activeRoom
    ? `${activeRoom.target_temperature}°C`
    : "22.5°C";
  const energyDisplay = dailyKwh !== undefined ? `${dailyKwh.toFixed(1)} kWh` : `${totalWatts.toFixed(0)} W`;
  const humidityDisplay = humiditySensor
    ? `${Math.round(humiditySensor.current_value)}%`
    : weather
    ? `${weather.humidity_pct}%`
    : "45%";
  const isNominal = !safety || safety.overall_status === "nominal";

  return (
    <div className="relative overflow-hidden rounded-2xl border border-indigo-200/[0.1] bg-[#0B0E1A] shadow-2xl shadow-black/50">
      {/* Atmospheric Nighttime Architectural Living Room Backdrop */}
      <div className="pointer-events-none absolute inset-0">
        <svg
          viewBox="0 0 1200 420"
          preserveAspectRatio="xMidYMid slice"
          className="h-full w-full opacity-90"
          aria-hidden="true"
        >
          <defs>
            <linearGradient id="skyGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#09132B" />
              <stop offset="55%" stopColor="#121C38" />
              <stop offset="100%" stopColor="#0B0E1A" />
            </linearGradient>
            <radialGradient id="lampGlow" cx="22%" cy="46%" r="36%">
              <stop offset="0%" stopColor="#FBBF24" stopOpacity="0.45" />
              <stop offset="45%" stopColor="#F59E0B" stopOpacity="0.14" />
              <stop offset="100%" stopColor="#0B0E1A" stopOpacity="0" />
            </radialGradient>
            <radialGradient id="orbTableGlow" cx="49%" cy="80%" r="22%">
              <stop offset="0%" stopColor="#6366F1" stopOpacity="0.48" />
              <stop offset="60%" stopColor="#38BDF8" stopOpacity="0.14" />
              <stop offset="100%" stopColor="#0B0E1A" stopOpacity="0" />
            </radialGradient>
          </defs>
          <rect width="1200" height="420" fill="url(#skyGrad)" />
          {/* Skyline silhouette */}
          <g fill="#0A1124" opacity="0.88">
            <rect x="330" y="130" width="44" height="190" rx="2" />
            <rect x="385" y="105" width="58" height="215" rx="2" />
            <rect x="455" y="145" width="38" height="175" rx="2" />
            <rect x="515" y="92" width="64" height="228" rx="2" />
            <rect x="595" y="128" width="48" height="192" rx="2" />
            <rect x="665" y="110" width="52" height="210" rx="2" />
            <rect x="735" y="140" width="42" height="180" rx="2" />
            <rect x="795" y="98" width="58" height="222" rx="2" />
            <rect x="875" y="134" width="46" height="186" rx="2" />
            <rect x="945" y="112" width="62" height="208" rx="2" />
          </g>
          {/* City window lights */}
          <g fill="#FDE68A" opacity="0.35">
            <rect x="396" y="120" width="5" height="5" />
            <rect x="412" y="136" width="5" height="5" />
            <rect x="530" y="112" width="6" height="5" />
            <rect x="548" y="142" width="6" height="5" />
            <rect x="680" y="132" width="5" height="5" />
            <rect x="812" y="118" width="6" height="5" />
            <rect x="830" y="150" width="5" height="5" />
            <rect x="962" y="130" width="6" height="5" />
          </g>
          {/* Window mullions */}
          <rect x="580" y="0" width="8" height="320" fill="#060811" opacity="0.85" />
          <rect x="860" y="0" width="8" height="320" fill="#060811" opacity="0.85" />
          {/* Warm ambient floor lamp + lounge silhouette */}
          <rect width="1200" height="420" fill="url(#lampGlow)" />
          <path d="M 185 155 L 255 155 L 268 192 L 172 192 Z" fill="#FDE68A" opacity="0.82" />
          <rect x="218" y="192" width="4" height="170" fill="#1E2438" />
          <path d="M 110 295 Q 110 250 155 250 L 385 250 Q 425 250 425 295 L 425 365 L 110 365 Z" fill="#13182B" opacity="0.92" />
          <path d="M 650 285 Q 650 252 685 252 L 800 252 Q 832 252 832 285 L 832 365 L 650 365 Z" fill="#14192E" opacity="0.88" />
          {/* Coffee table + Ziva smart hub orb */}
          <ellipse cx="535" cy="346" rx="115" ry="24" fill="#151B30" opacity="0.95" />
          <rect width="1200" height="420" fill="url(#orbTableGlow)" />
          <ellipse cx="535" cy="330" rx="22" ry="8" fill="#1F294A" stroke="#818CF8" strokeWidth="1.5" />
        </svg>
        <div className="absolute inset-0 bg-gradient-to-t from-[#0B0E1A] via-[#0B0E1A]/45 to-[#080B14]/75" />
      </div>

      <div className="relative z-10 flex min-h-[250px] flex-col justify-between p-5 sm:p-6">
        {/* Top greeting row */}
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-slate-300">{getGreeting()}</p>
            <h2 className="mt-0.5 text-2xl font-bold tracking-tight text-white sm:text-3xl">
              {userName} <span aria-hidden="true">👋</span>
            </h2>
            <p className="mt-1 text-xs text-slate-300/85">
              Here&apos;s what&apos;s happening in your smart home today.
            </p>
          </div>

          <div className="rounded-xl border border-white/10 bg-black/35 px-3.5 py-2 text-right backdrop-blur-md">
            <div className="flex items-center justify-end gap-1.5 text-xs font-semibold">
              <ShieldCheck className={isNominal ? "h-4 w-4 text-emerald-400" : "h-4 w-4 text-amber-400"} />
              <span className={isNominal ? "text-emerald-400" : "text-amber-300"}>
                {isNominal ? "Home is secure" : "Safety alert active"}
              </span>
            </div>
            <p className="mt-0.5 text-[11px] text-slate-300">
              {isNominal
                ? "All systems normal"
                : `${safety?.alert_count ?? 1} active alert(s)`}
            </p>
          </div>
        </div>

        {/* Bottom room header + quick-stat glass pills */}
        <div className="mt-10 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-2xl font-semibold tracking-tight text-white">
              {selectedRoomId === "all" ? "Whole Home" : activeRoom?.name || "Living Room"}
            </h3>
            <div className="flex flex-wrap gap-1.5">
              <button
                type="button"
                onClick={() => onSelectRoom("all")}
                className={`rounded-full border px-3 py-1 text-xs font-medium backdrop-blur-md transition-all ${
                  selectedRoomId === "all"
                    ? "border-indigo-400/60 bg-indigo-500/30 text-white"
                    : "border-white/10 bg-black/35 text-slate-300 hover:bg-white/10"
                }`}
              >
                All Rooms
              </button>
              {rooms.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => onSelectRoom(r.id)}
                  className={`rounded-full border px-3 py-1 text-xs font-medium backdrop-blur-md transition-all ${
                    selectedRoomId === r.id
                      ? "border-indigo-400/60 bg-indigo-500/30 text-white"
                      : "border-white/10 bg-black/35 text-slate-300 hover:bg-white/10"
                  }`}
                >
                  {r.name}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-black/45 px-3 py-1.5 text-xs font-medium text-slate-100 backdrop-blur-md">
              <Thermometer className="h-3.5 w-3.5 text-sky-400" />
              {tempDisplay}
            </div>
            <div className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-black/45 px-3 py-1.5 text-xs font-medium text-slate-100 backdrop-blur-md">
              <Zap className="h-3.5 w-3.5 text-indigo-400" />
              {energyDisplay}
            </div>
            <div className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-black/45 px-3 py-1.5 text-xs font-medium text-slate-100 backdrop-blur-md">
              <Droplets className="h-3.5 w-3.5 text-cyan-400" />
              {humidityDisplay}
            </div>
            <div className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-black/45 px-3 py-1.5 text-xs font-medium text-slate-100 backdrop-blur-md">
              <Leaf className="h-3.5 w-3.5 text-emerald-400" />
              {isNominal ? "Good" : "Watch"}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
