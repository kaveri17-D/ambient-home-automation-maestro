"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  Bell,
  Bot,
  CheckSquare,
  Cpu,
  DoorOpen,
  Home,
  LayoutDashboard,
  LogOut,
  Menu,
  Plug,
  Radio,
  Settings,
  Sliders,
  Sparkles,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";

import { useAmbient } from "@/components/providers/ambient-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const PUBLIC_PATHS = new Set(["/login", "/register"]);

const NAV_ITEMS = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/devices", label: "Devices", icon: Cpu },
  { href: "/integrations", label: "Integrations", icon: Plug },
  { href: "/rooms", label: "Rooms", icon: DoorOpen },
  { href: "/automations", label: "Automations", icon: Sliders },
  { href: "/sensors", label: "Telemetry", icon: Activity },
  { href: "/ai", label: "Ziva AI", icon: Bot },
  { href: "/productivity", label: "Productivity", icon: CheckSquare },
  { href: "/simulator", label: "Simulator", icon: Radio },
  { href: "/activity", label: "Security & Alerts", icon: Bell },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { user, authLoading, wsConnected, simulatorStatus, notifications, logout, error, clearError } =
    useAmbient();
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (!mobileOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileOpen]);

  if (authLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#060810] text-slate-300">
        <div className="flex items-center gap-3 rounded-2xl border border-indigo-400/20 bg-[#0D101D]/90 px-5 py-3 shadow-xl shadow-indigo-950/30">
          <Sparkles className="h-5 w-5 animate-pulse text-indigo-400" />
          <span className="text-sm font-medium">Initializing Ambient Maestro...</span>
        </div>
      </div>
    );
  }

  if (!user) {
    if (PUBLIC_PATHS.has(pathname)) {
      return <>{children}</>;
    }
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#060810] text-slate-300">
        <span className="text-sm text-slate-400">Redirecting to login...</span>
      </div>
    );
  }

  const unreadCount = notifications.filter((n) => !n.is_read).length;
  const initials = (user.full_name || user.email || "M")
    .split(" ")
    .map((p) => p[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  return (
    <div className="flex min-h-screen bg-[#060810] text-foreground">
      {/* Desktop Sidebar */}
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col border-r border-white/[0.06] bg-[#080B14]/95 backdrop-blur-xl lg:flex">
        <div className="flex h-20 items-center gap-3 px-5">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500/30 to-violet-600/20 text-indigo-300 ring-1 ring-indigo-400/40 shadow-[0_0_20px_rgba(99,102,241,0.25)]">
            <Home className="h-5 w-5" />
          </div>
          <div>
            <p className="text-sm font-bold tracking-tight text-white">Ambient Maestro</p>
            <p className="text-[11px] text-slate-400">Smart Home Hub</p>
          </div>
        </div>

        <nav className="flex-1 space-y-1 px-3 py-2">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "flex items-center justify-between rounded-xl px-3.5 py-2.5 text-sm font-medium transition-all",
                  active
                    ? "bg-indigo-500/15 text-white ring-1 ring-indigo-400/25 shadow-sm shadow-indigo-500/10"
                    : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-100"
                )}
              >
                <span className="flex items-center gap-3">
                  <Icon className={cn("h-4 w-4", active ? "text-indigo-400" : "text-slate-500")} />
                  {item.label}
                </span>
                {item.href === "/activity" && unreadCount > 0 && (
                  <Badge variant="warning" className="px-1.5 py-0 text-[10px]">
                    {unreadCount}
                  </Badge>
                )}
              </Link>
            );
          })}
        </nav>

        {/* Bottom Pinned Profile Card */}
        <div className="border-t border-white/[0.06] p-4">
          <div className="flex items-center gap-3 rounded-xl border border-white/[0.06] bg-white/[0.03] p-2.5">
            <div className="relative flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-indigo-500 to-violet-600 text-xs font-bold text-white">
              {initials}
              <span className="absolute bottom-0 right-0 h-2.5 w-2.5 rounded-full border-2 border-[#080B14] bg-emerald-400" />
            </div>
            <div className="min-w-0 flex-1">
              <p className="truncate text-xs font-semibold text-white">{user.full_name}</p>
              <p className="truncate text-[11px] text-slate-400">Home Owner · {user.role}</p>
            </div>
            <Button
              variant="ghost"
              size="icon"
              className="h-8 w-8 shrink-0 text-slate-400 hover:text-white"
              onClick={logout}
              title="Sign Out"
              aria-label="Sign Out"
            >
              <LogOut className="h-4 w-4" />
            </Button>
          </div>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Mobile navigation"
          className="fixed inset-0 z-50 flex lg:hidden"
        >
          <div className="fixed inset-0 bg-black/75 backdrop-blur-sm" onClick={() => setMobileOpen(false)} />
          <aside className="relative z-10 flex w-64 flex-col overflow-y-auto border-r border-white/[0.08] bg-[#080B14] p-4">
            <div className="mb-5 flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-500/20 text-indigo-300 ring-1 ring-indigo-400/30">
                  <Home className="h-4 w-4" />
                </div>
                <span className="text-sm font-bold text-white">Ambient Maestro</span>
              </div>
              <Button
                variant="ghost"
                size="icon"
                aria-label="Close navigation"
                onClick={() => setMobileOpen(false)}
              >
                <X className="h-4 w-4" />
              </Button>
            </div>
            <nav className="flex-1 space-y-1">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const active = pathname === item.href;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setMobileOpen(false)}
                    className={cn(
                      "flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm font-medium",
                      active
                        ? "bg-indigo-500/15 text-white ring-1 ring-indigo-400/25"
                        : "text-slate-400 hover:bg-white/[0.04] hover:text-white"
                    )}
                  >
                    <Icon className={cn("h-4 w-4", active ? "text-indigo-400" : "text-slate-500")} />
                    {item.label}
                  </Link>
                );
              })}
            </nav>
            <Button variant="outline" size="sm" onClick={logout} className="mt-4">
              <LogOut className="h-4 w-4" />
              Sign Out
            </Button>
          </aside>
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col bg-[radial-gradient(ellipse_at_top,_rgba(79,70,229,0.08),_transparent_55%)]">
        <header className="flex h-16 items-center justify-between border-b border-white/[0.06] bg-[#080B14]/70 px-4 backdrop-blur-md md:px-6">
          <div className="flex items-center gap-3">
            <Button
              variant="ghost"
              size="icon"
              className="lg:hidden"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </Button>
            <h1 className="text-sm font-semibold text-white md:text-base">
              {NAV_ITEMS.find((i) => i.href === pathname)?.label || "Ambient Maestro"}
            </h1>
          </div>

          <div className="flex items-center gap-2">
            <Badge variant={wsConnected ? "success" : "destructive"} className="gap-1.5">
              {wsConnected ? <Wifi className="h-3 w-3" /> : <WifiOff className="h-3 w-3" />}
              <span className="hidden sm:inline">{wsConnected ? "Live WS" : "Reconnecting"}</span>
            </Badge>

            <Link href="/simulator">
              <Badge variant={simulatorStatus?.enabled ? "default" : "secondary"} className="gap-1.5">
                <Radio className="h-3 w-3" />
                <span className="hidden sm:inline">
                  Sim: {simulatorStatus?.enabled ? "Active" : "Paused"}
                </span>
              </Badge>
            </Link>

            <Link href="/activity">
              <Button variant="ghost" size="icon" className="relative" aria-label="Notifications">
                <Bell className="h-4 w-4" />
                {unreadCount > 0 && (
                  <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-amber-400" />
                )}
              </Button>
            </Link>
          </div>
        </header>

        {error && (
          <div className="mx-4 mt-4 flex items-center justify-between rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-200 md:mx-6">
            <span>{error}</span>
            <button onClick={clearError} className="underline">
              Dismiss
            </button>
          </div>
        )}

        <main className="flex-1 p-4 md:p-6">{children}</main>
      </div>
    </div>
  );
}
