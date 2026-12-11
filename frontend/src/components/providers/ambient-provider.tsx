"use client";

import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";

import { api, getLiveWsUrl, getStoredToken, setStoredToken } from "@/lib/api";
import type {
  AutomationExecution,
  AutomationRule,
  Device,
  EnergyInsights,
  NotificationItem,
  Room,
  SafetyInsights,
  Sensor,
  SimulatorStatus,
  SystemHealth,
  TokenResponse,
  User,
  WeatherInfo,
} from "@/types/ambient";

interface AmbientContextValue {
  user: User | null;
  authLoading: boolean;
  wsConnected: boolean;
  error: string | null;
  rooms: Room[];
  devices: Device[];
  sensors: Sensor[];
  rules: AutomationRule[];
  executions: AutomationExecution[];
  notifications: NotificationItem[];
  simulatorStatus: SimulatorStatus | null;
  health: SystemHealth | null;
  energy: EnergyInsights | null;
  safety: SafetyInsights | null;
  weather: WeatherInfo | null;
  refreshAll: () => Promise<void>;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, fullName: string, password: string) => Promise<void>;
  completeTokenLogin: (res: TokenResponse) => Promise<void>;
  logout: () => void;
  clearError: () => void;
}

const AmbientContext = createContext<AmbientContextValue | null>(null);

const PUBLIC_ROUTES = new Set(["/login", "/register"]);

export function AmbientProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();

  const [user, setUser] = useState<User | null>(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [wsConnected, setWsConnected] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [rooms, setRooms] = useState<Room[]>([]);
  const [devices, setDevices] = useState<Device[]>([]);
  const [sensors, setSensors] = useState<Sensor[]>([]);
  const [rules, setRules] = useState<AutomationRule[]>([]);
  const [executions, setExecutions] = useState<AutomationExecution[]>([]);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [simulatorStatus, setSimulatorStatus] = useState<SimulatorStatus | null>(null);
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [energy, setEnergy] = useState<EnergyInsights | null>(null);
  const [safety, setSafety] = useState<SafetyInsights | null>(null);
  const [weather, setWeather] = useState<WeatherInfo | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const bootstrappedRef = useRef<boolean>(false);

  const handleUnauthorized = useCallback(() => {
    setStoredToken(null);
    bootstrappedRef.current = false;
    setUser(null);
    setWsConnected(false);
    wsRef.current?.close();
    if (!PUBLIC_ROUTES.has(pathname)) {
      router.replace("/login");
    }
  }, [pathname, router]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const onUnauth = () => handleUnauthorized();
    window.addEventListener("ambient:unauthorized", onUnauth);
    return () => window.removeEventListener("ambient:unauthorized", onUnauth);
  }, [handleUnauthorized]);

  const refreshAll = useCallback(async () => {
    if (!getStoredToken()) return;
    try {
      const [
        roomsRes,
        devicesRes,
        sensorsRes,
        rulesRes,
        execRes,
        notifRes,
        simRes,
        healthRes,
        energyRes,
        safetyRes,
        weatherRes,
      ] = await Promise.all([
        api.listRooms(),
        api.listDevices(),
        api.listSensors(),
        api.listRules(),
        api.listExecutions(),
        api.listNotifications(),
        api.getSimulatorStatus(),
        api.health(),
        api.getEnergyInsights(),
        api.getSafetyInsights(),
        api.getWeather(),
      ]);
      setRooms(roomsRes);
      setDevices(devicesRes);
      setSensors(sensorsRes);
      setRules(rulesRes);
      setExecutions(execRes);
      setNotifications(notifRes);
      setSimulatorStatus(simRes);
      setHealth(healthRes);
      setEnergy(energyRes);
      setSafety(safetyRes);
      setWeather(weatherRes);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to synchronize with Maestro backend.");
    }
  }, []);

  useEffect(() => {
    let active = true;
    async function bootstrap() {
      const token = getStoredToken();
      if (!token) {
        bootstrappedRef.current = false;
        setUser(null);
        setAuthLoading(false);
        if (!PUBLIC_ROUTES.has(pathname)) {
          router.replace("/login");
        }
        return;
      }
      if (bootstrappedRef.current && user) {
        setAuthLoading(false);
        if (PUBLIC_ROUTES.has(pathname)) {
          router.replace("/");
        }
        return;
      }
      try {
        const me = await api.me();
        if (!active) return;
        setUser(me);
        bootstrappedRef.current = true;
        await refreshAll();
        if (PUBLIC_ROUTES.has(pathname)) {
          router.replace("/");
        }
      } catch {
        setStoredToken(null);
        bootstrappedRef.current = false;
        setUser(null);
        if (!PUBLIC_ROUTES.has(pathname)) {
          router.replace("/login");
        }
      } finally {
        if (active) setAuthLoading(false);
      }
    }
    bootstrap();
    return () => {
      active = false;
    };
  }, [pathname, refreshAll, router, user]);

  // Live WebSocket subscription when authenticated
  useEffect(() => {
    if (!user) return;
    const token = getStoredToken();
    if (!token) return;

    let cancelled = false;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;

    function connect() {
      if (cancelled) return;
      const ws = new WebSocket(getLiveWsUrl(), ["ziva.bearer", token ?? ""]);
      wsRef.current = ws;

      ws.onopen = () => {
        if (!cancelled) setWsConnected(true);
      };

      ws.onclose = () => {
        if (!cancelled) {
          setWsConnected(false);
          reconnectTimer = setTimeout(connect, 3000);
        }
      };

      ws.onerror = () => {
        ws.close();
      };

      ws.onmessage = (evt) => {
        try {
          const envelope = JSON.parse(evt.data) as { type: string; data: Record<string, unknown> };
          if (envelope.type === "sensor_reading") {
            const d = envelope.data;
            const sid = Number(d.sensor_id);
            const val = Number(d.value);
            const recordedAt = String(d.recorded_at || new Date().toISOString());
            setSensors((prev) =>
              prev.map((s) =>
                s.id === sid ? { ...s, current_value: val, last_reading_at: recordedAt } : s
              )
            );
            if (d.sensor_type === "occupancy") {
              const rid = Number(d.room_id);
              setRooms((prev) =>
                prev.map((r) => (r.id === rid ? { ...r, is_occupied: val >= 0.5 } : r))
              );
            }
            if (d.sensor_type === "smoke" || d.sensor_type === "gas") {
              api.getSafetyInsights().then(setSafety).catch(() => {});
            }
          } else if (envelope.type === "device_state") {
            const d = envelope.data;
            const did = Number(d.id);
            setDevices((prev) =>
              prev.map((dev) =>
                dev.id === did
                  ? {
                      ...dev,
                      is_online: Boolean(d.is_online),
                      is_on: Boolean(d.is_on),
                      state_payload: (d.state_payload as Record<string, unknown>) || dev.state_payload,
                      power_watts: Number(d.power_watts ?? dev.power_watts),
                    }
                  : dev
              )
            );
            api.getEnergyInsights().then(setEnergy).catch(() => {});
            api.getSafetyInsights().then(setSafety).catch(() => {});
          } else if (envelope.type === "simulator_status") {
            setSimulatorStatus(envelope.data as unknown as SimulatorStatus);
          } else if (envelope.type === "notification") {
            const notif = envelope.data as unknown as NotificationItem;
            setNotifications((prev) => [notif, ...prev.filter((n) => n.id !== notif.id)].slice(0, 40));
          } else if (envelope.type === "automation_executed") {
            api.listExecutions().then(setExecutions).catch(() => {});
            api.listRules().then(setRules).catch(() => {});
            api.getEnergyInsights().then(setEnergy).catch(() => {});
            api.getSafetyInsights().then(setSafety).catch(() => {});
          }
        } catch {
          // ignore malformed frames
        }
      };
    }

    connect();
    return () => {
      cancelled = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      wsRef.current?.close();
    };
  }, [user]);

  const applyAuthSession = useCallback(
    async (res: TokenResponse) => {
      setStoredToken(res.access_token);
      setUser(res.user);
      await refreshAll();
      router.replace("/");
    },
    [refreshAll, router]
  );

  const login = async (email: string, password: string) => {
    const res = await api.login(email, password);
    await applyAuthSession(res);
  };

  const register = async (email: string, fullName: string, password: string) => {
    const res = await api.register(email, fullName, password);
    await applyAuthSession(res);
  };

  const completeTokenLogin = useCallback(
    async (res: TokenResponse) => {
      await applyAuthSession(res);
    },
    [applyAuthSession]
  );

  const logout = () => {
    void api.logout().catch(() => {});
    setStoredToken(null);
    bootstrappedRef.current = false;
    setUser(null);
    setWsConnected(false);
    wsRef.current?.close();
    router.replace("/login");
  };

  return (
    <AmbientContext.Provider
      value={{
        user,
        authLoading,
        wsConnected,
        error,
        rooms,
        devices,
        sensors,
        rules,
        executions,
        notifications,
        simulatorStatus,
        health,
        energy,
        safety,
        weather,
        refreshAll,
        login,
        register,
        completeTokenLogin,
        logout,
        clearError: () => setError(null),
      }}
    >
      {children}
    </AmbientContext.Provider>
  );
}

export function useAmbient() {
  const ctx = useContext(AmbientContext);
  if (!ctx) {
    throw new Error("useAmbient must be used inside AmbientProvider");
  }
  return ctx;
}
