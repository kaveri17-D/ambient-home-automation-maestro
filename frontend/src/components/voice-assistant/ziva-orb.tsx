"use client";

import React, { useId } from "react";

import { cn } from "@/lib/utils";

export function ZivaOrb({
  size = "lg",
  active = false,
  className,
}: {
  size?: "sm" | "md" | "lg";
  active?: boolean;
  className?: string;
}) {
  const uid = useId().replace(/:/g, "");
  const coreId = `orbCore-${uid}`;
  const ribbonId = `ribbonOne-${uid}`;
  const dims =
    size === "sm" ? "h-6 w-6" : size === "md" ? "h-20 w-20" : "h-32 w-32";

  return (
    <div className={cn("relative inline-flex items-center justify-center", dims, className)}>
      {/* Outer Ambient Halo */}
      <div
        className={cn(
          "absolute inset-0 rounded-full bg-gradient-to-tr from-blue-500/40 via-indigo-500/35 to-fuchsia-500/40 blur-2xl transition-all duration-500",
          active ? "scale-125 opacity-95" : "scale-105 opacity-70"
        )}
      />

      {/* Luminous Glass Sphere */}
      <div
        className={cn(
          "relative h-full w-full overflow-hidden rounded-full border border-sky-300/35 bg-[#050816] shadow-[0_0_40px_rgba(59,130,246,0.45),inset_0_0_24px_rgba(139,92,246,0.5)]",
          size === "lg" && "animate-orb-float"
        )}
      >
        <svg viewBox="0 0 120 120" className="h-full w-full animate-orb-spin" aria-hidden="true">
          <defs>
            <radialGradient id={coreId} cx="35%" cy="30%" r="70%">
              <stop offset="0%" stopColor="#38BDF8" stopOpacity="0.85" />
              <stop offset="45%" stopColor="#4F46E5" stopOpacity="0.65" />
              <stop offset="85%" stopColor="#9333EA" stopOpacity="0.4" />
              <stop offset="100%" stopColor="#050816" stopOpacity="0.95" />
            </radialGradient>
            <linearGradient id={ribbonId} x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor="#67E8F9" stopOpacity="0.95" />
              <stop offset="50%" stopColor="#818CF8" stopOpacity="0.85" />
              <stop offset="100%" stopColor="#E879F9" stopOpacity="0.9" />
            </linearGradient>
          </defs>
          <circle cx="60" cy="60" r="58" fill={`url(#${coreId})`} opacity="0.55" />
          <path
            d="M 18 68 Q 42 18, 92 42 Q 112 72, 62 102 Q 28 96, 18 68 Z"
            fill="none"
            stroke={`url(#${ribbonId})`}
            strokeWidth="3.5"
            opacity="0.9"
          />
          <path
            d="M 24 38 Q 68 12, 98 66 Q 74 108, 28 84 Q 10 60, 24 38 Z"
            fill="none"
            stroke="#38BDF8"
            strokeWidth="2.5"
            opacity="0.75"
          />
          <ellipse cx="44" cy="36" rx="22" ry="11" fill="#BAE6FD" opacity="0.22" />
        </svg>

        {/* Glass Specular Ring */}
        <div className="pointer-events-none absolute inset-0 rounded-full ring-1 ring-inset ring-white/25" />
      </div>
    </div>
  );
}
