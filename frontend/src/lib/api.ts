import type {
  AIChatResult,
  AICommandResponse,
  AIProviderStatusReport,
  AutomationExecution,
  AutomationRule,
  Device,
  DeviceEvent,
  EnergyInsights,
  GoogleAuthStatus,
  NotificationItem,
  Room,
  SafetyInsights,
  Sensor,
  SensorReading,
  SimulatorStatus,
  SystemHealth,
  TokenResponse,
  User,
  VoiceChatResult,
  VoiceLanguageEntry,
  VoicePreference,
  VoiceTranscribeResult,
  WeatherInfo,
} from "@/types/ambient";

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL?.trim().replace(/\/$/, "");
  if (typeof window !== "undefined") {
    const { origin, hostname } = window.location;
    if (configured && configured === origin) {
      return "";
    }
    if (!configured && hostname !== "localhost" && hostname !== "127.0.0.1") {
      return "";
    }
  }
  return configured || "http://localhost:8000";
}

export function getWsUrl(path: "/ws/live" | "/ws/voice"): string {
  const configured = process.env.NEXT_PUBLIC_WS_URL?.trim();
  if (configured) {
    return path === "/ws/live" ? configured : configured.replace(/\/ws\/live$/, path);
  }
  if (typeof window !== "undefined") {
    const { protocol, host, hostname } = window.location;
    if (hostname !== "localhost" && hostname !== "127.0.0.1") {
      const wsProto = protocol === "https:" ? "wss:" : "ws:";
      return `${wsProto}//${host}${path}`;
    }
  }
  return `ws://localhost:8000${path}`;
}

export const getLiveWsUrl = (): string => getWsUrl("/ws/live");
export const getVoiceWsUrl = (): string => getWsUrl("/ws/voice");

export const API_BASE_URL = getApiBaseUrl();
export const WS_BASE_URL = getLiveWsUrl();
export const VOICE_WS_URL = getVoiceWsUrl();

const TOKEN_STORAGE_KEY = "ambient_maestro_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await fetch(`${getApiBaseUrl()}${path}`, {
    ...init,
    headers,
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const errBody = await res.json();
      if (typeof errBody?.detail === "string") {
        detail = errBody.detail;
      } else if (Array.isArray(errBody?.detail)) {
        detail = errBody.detail.map((e: { msg?: string }) => e.msg).join(", ");
      }
    } catch {
      // ignore non-json error bodies
    }
    if (res.status === 401 && typeof window !== "undefined") {
      setStoredToken(null);
      if (
        !path.startsWith("/api/v1/auth/login") &&
        !path.startsWith("/api/v1/auth/register") &&
        !path.startsWith("/api/v1/auth/google/exchange")
      ) {
        window.dispatchEvent(new CustomEvent("ambient:unauthorized"));
      }
    }
    throw new ApiError(detail, res.status);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => request<SystemHealth>("/health"),

  // Auth
  login: (email: string, password: string) =>
    request<TokenResponse>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  register: (email: string, full_name: string, password: string) =>
    request<TokenResponse>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, full_name, password }),
    }),
  logout: () =>
    request<{ detail: string }>("/api/v1/auth/logout", {
      method: "POST",
      credentials: "include",
    }),
  getGoogleAuthStatus: () => request<GoogleAuthStatus>("/api/v1/auth/google/status"),
  getGoogleLoginRedirectUrl: (returnTo: "/login" | "/register") => {
    const origin = typeof window !== "undefined" ? window.location.origin : "";
    const params = new URLSearchParams({
      redirect: "true",
      return_to: returnTo,
      ...(origin ? { frontend_origin: origin } : {}),
    });
    return `${getApiBaseUrl()}/api/v1/auth/google/login?${params.toString()}`;
  },
  exchangeGoogleOAuth: () =>
    request<TokenResponse>("/api/v1/auth/google/exchange", {
      method: "POST",
      credentials: "include",
    }),
  me: () => request<User>("/api/v1/auth/me"),

  // Rooms
  listRooms: () => request<Room[]>("/api/v1/rooms"),
  createRoom: (payload: {
    name: string;
    floor: string;
    room_type: string;
    target_temperature: number;
  }) =>
    request<Room>("/api/v1/rooms", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateRoom: (id: number, payload: Partial<Room>) =>
    request<Room>(`/api/v1/rooms/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteRoom: (id: number) =>
    request<void>(`/api/v1/rooms/${id}`, { method: "DELETE" }),

  // Devices
  listDevices: (roomId?: number) =>
    request<Device[]>(roomId ? `/api/v1/devices?room_id=${roomId}` : "/api/v1/devices"),
  createDevice: (payload: {
    room_id: number;
    name: string;
    device_type: string;
    protocol: string;
    hardware_id: string;
    is_on?: boolean;
    state_payload?: Record<string, unknown>;
  }) =>
    request<Device>("/api/v1/devices", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  controlDevice: (
    id: number,
    payload: {
      is_on?: boolean;
      state_payload?: Record<string, unknown>;
      manual_override_minutes?: number;
    }
  ) =>
    request<Device>(`/api/v1/devices/${id}/control`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getDeviceEvents: (id: number) =>
    request<DeviceEvent[]>(`/api/v1/devices/${id}/events`),
  deleteDevice: (id: number) =>
    request<void>(`/api/v1/devices/${id}`, { method: "DELETE" }),
  updateDevice: (
    id: number,
    payload: { name?: string; room_id?: number; mqtt_topic?: string | null; is_online?: boolean }
  ) =>
    request<Device>(`/api/v1/devices/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  // Sensors
  listSensors: (roomId?: number) =>
    request<Sensor[]>(roomId ? `/api/v1/sensors?room_id=${roomId}` : "/api/v1/sensors"),
  createSensor: (payload: {
    room_id: number;
    name: string;
    sensor_type: string;
    unit: string;
    hardware_id: string;
    current_value?: number;
  }) =>
    request<Sensor>("/api/v1/sensors", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteSensor: (id: number) =>
    request<void>(`/api/v1/sensors/${id}`, { method: "DELETE" }),
  postSensorReading: (id: number, value: number) =>
    request<SensorReading>(`/api/v1/sensors/${id}/readings`, {
      method: "POST",
      body: JSON.stringify({ value }),
    }),
  getSensorHistory: (id: number, limit = 30) =>
    request<SensorReading[]>(`/api/v1/sensors/${id}/history?limit=${limit}`),

  // Automations
  listRules: () => request<AutomationRule[]>("/api/v1/automations"),
  createRule: (payload: Record<string, unknown>) =>
    request<AutomationRule>("/api/v1/automations", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateRule: (id: number, payload: Record<string, unknown>) =>
    request<AutomationRule>(`/api/v1/automations/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  toggleRule: (id: number) =>
    request<AutomationRule>(`/api/v1/automations/${id}/toggle`, {
      method: "POST",
    }),
  runRule: (id: number) =>
    request<AutomationExecution>(`/api/v1/automations/${id}/run`, {
      method: "POST",
    }),
  deleteRule: (id: number) =>
    request<void>(`/api/v1/automations/${id}`, { method: "DELETE" }),
  listExecutions: () =>
    request<AutomationExecution[]>("/api/v1/automations/executions"),

  // Notifications
  listNotifications: () => request<NotificationItem[]>("/api/v1/notifications"),
  markRead: (id: number) =>
    request<NotificationItem>(`/api/v1/notifications/${id}/read`, {
      method: "PATCH",
    }),
  markAllRead: () =>
    request<{ updated: number }>("/api/v1/notifications/read-all", {
      method: "POST",
    }),

  // AI Maestro & Stage 5 Ziva Chat
  aiChat: (payload: {
    message: string;
    session_id?: string | null;
    language?: string;
    context_ref?: string;
    include_tts?: boolean;
  }) =>
    request<AIChatResult>("/api/v1/ai/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getAIProvidersStatus: () => request<AIProviderStatusReport>("/api/v1/ai/providers/status"),
  sendAICommand: (command: string, input_mode: "text" | "voice" = "text") =>
    request<AICommandResponse>("/api/v1/ai/command", {
      method: "POST",
      body: JSON.stringify({ command, input_mode }),
    }),
  listAIHistory: () => request<AICommandResponse[]>("/api/v1/ai/history"),
  getEnergyInsights: () => request<EnergyInsights>("/api/v1/ai/insights/energy"),
  getSafetyInsights: () => request<SafetyInsights>("/api/v1/ai/insights/safety"),
  getWeather: () => request<WeatherInfo>("/api/v1/ai/weather"),

  // Simulator
  getSimulatorStatus: () => request<SimulatorStatus>("/api/v1/simulator/status"),
  toggleSimulator: (enabled: boolean, tick_seconds?: number) =>
    request<SimulatorStatus>("/api/v1/simulator/toggle", {
      method: "POST",
      body: JSON.stringify({ enabled, tick_seconds }),
    }),
  overrideSimulatorSensor: (sensor_id: number, value: number) =>
    request<Sensor>("/api/v1/simulator/sensor-override", {
      method: "POST",
      body: JSON.stringify({ sensor_id, value }),
    }),
  clearSimulatorSensorOverride: (sensor_id?: number) =>
    request<SimulatorStatus>(
      sensor_id !== undefined
        ? `/api/v1/simulator/sensor-override?sensor_id=${sensor_id}`
        : "/api/v1/simulator/sensor-override",
      { method: "DELETE" }
    ),
  triggerSimulatorEvent: (room_id: number, event_kind: string) =>
    request<Record<string, unknown>>("/api/v1/simulator/trigger-event", {
      method: "POST",
      body: JSON.stringify({ room_id, event_kind }),
    }),
  setSimulatorDeviceConnectivity: (device_id: number, is_online: boolean) =>
    request<Device>("/api/v1/simulator/device-connectivity", {
      method: "POST",
      body: JSON.stringify({ device_id, is_online }),
    }),

  // Ziva Voice Infrastructure (Stage 1)
  getVoiceLanguages: () => request<VoiceLanguageEntry[]>("/api/v1/voice/languages"),
  getVoicePreferences: () => request<VoicePreference>("/api/v1/voice/preferences"),
  updateVoicePreferences: (payload: Partial<VoicePreference>) =>
    request<VoicePreference>("/api/v1/voice/preferences", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  transcribeVoice: (payload: {
    session_uuid?: string | null;
    audio_base64?: string;
    audio_format?: "wav" | "pcm16" | "webm" | "ogg";
    sample_rate?: number;
    text_hint?: string;
    language_hint?: string;
  }) =>
    request<VoiceTranscribeResult>("/api/v1/voice/transcribe", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  chatVoice: (payload: {
    session_uuid?: string | null;
    text?: string;
    audio_base64?: string;
    audio_format?: "wav" | "pcm16" | "webm" | "ogg";
    sample_rate?: number;
    language_hint?: string;
    include_tts?: boolean;
  }) =>
    request<VoiceChatResult>("/api/v1/voice/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getVoiceSessionTurns: (session_uuid: string, limit = 30) =>
    request<import("@/types/ambient").VoiceTurnRecord[]>(
      `/api/v1/voice/sessions/${encodeURIComponent(session_uuid)}/turns?limit=${limit}`
    ),

  // Productivity
  getProductivity: () =>
    request<import("@/types/ambient").ProductivityOverview>("/api/v1/productivity"),
  createReminder: (payload: { title: string; due_at?: string | null; notes?: string }) =>
    request<import("@/types/ambient").ZivaReminder>("/api/v1/productivity/reminders", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateReminder: (id: number, payload: { title?: string; is_completed?: boolean }) =>
    request<import("@/types/ambient").ZivaReminder>(`/api/v1/productivity/reminders/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteReminder: (id: number) =>
    request<void>(`/api/v1/productivity/reminders/${id}`, { method: "DELETE" }),
  createAlarm: (payload: { label: string; time_of_day: string; days_of_week?: string[] }) =>
    request<import("@/types/ambient").ZivaAlarm>("/api/v1/productivity/alarms", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateAlarm: (id: number, payload: { is_enabled?: boolean; label?: string; time_of_day?: string }) =>
    request<import("@/types/ambient").ZivaAlarm>(`/api/v1/productivity/alarms/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteAlarm: (id: number) =>
    request<void>(`/api/v1/productivity/alarms/${id}`, { method: "DELETE" }),
  createTimer: (payload: { label: string; duration_seconds: number }) =>
    request<import("@/types/ambient").ZivaTimer>("/api/v1/productivity/timers", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateTimer: (id: number, payload: { status: "running" | "paused" | "cancelled" | "completed" }) =>
    request<import("@/types/ambient").ZivaTimer>(`/api/v1/productivity/timers/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteTimer: (id: number) =>
    request<void>(`/api/v1/productivity/timers/${id}`, { method: "DELETE" }),
  createTask: (payload: { title: string; priority?: "low" | "medium" | "high"; due_date?: string | null }) =>
    request<import("@/types/ambient").ZivaTask>("/api/v1/productivity/tasks", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateTask: (id: number, payload: { title?: string; priority?: "low" | "medium" | "high"; is_completed?: boolean }) =>
    request<import("@/types/ambient").ZivaTask>(`/api/v1/productivity/tasks/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteTask: (id: number) =>
    request<void>(`/api/v1/productivity/tasks/${id}`, { method: "DELETE" }),

  // Calendar & Scheduled Actions
  createCalendarEvent: (payload: {
    title: string;
    start_at: string;
    end_at?: string;
    location?: string;
    description?: string;
    recurrence?: "none" | "daily" | "weekly" | "monthly";
  }) =>
    request<import("@/types/ambient").CalendarEvent>("/api/v1/productivity/calendar", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteCalendarEvent: (id: number) =>
    request<void>(`/api/v1/productivity/calendar/${id}`, { method: "DELETE" }),
  createScheduledAction: (payload: {
    device_id?: number | null;
    title: string;
    target_payload?: Record<string, unknown>;
    delay_minutes?: number;
    run_at?: string;
    recurrence?: "once" | "daily" | "weekdays";
  }) =>
    request<import("@/types/ambient").ScheduledAction>("/api/v1/productivity/scheduled-actions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  cancelScheduledAction: (id: number) =>
    request<void>(`/api/v1/productivity/scheduled-actions/${id}`, { method: "DELETE" }),
  runSchedulerTick: () =>
    request<{ executed_ids: number[]; failed_ids: number[]; completed_timer_ids: number[] }>(
      "/api/v1/productivity/scheduler/tick",
      { method: "POST" }
    ),

  // Long-Term Memories
  listMemories: (q?: string) =>
    request<import("@/types/ambient").UserMemory[]>(
      q ? `/api/v1/memories?q=${encodeURIComponent(q)}` : "/api/v1/memories"
    ),
  saveMemory: (payload: {
    category: "preference" | "household" | "device" | "routine" | "date" | "fact";
    memory_key: string;
    content: string;
  }) =>
    request<import("@/types/ambient").UserMemory>("/api/v1/memories", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteMemory: (id: number) =>
    request<void>(`/api/v1/memories/${id}`, { method: "DELETE" }),

  // Households
  listHouseholds: () => request<import("@/types/ambient").Household[]>("/api/v1/households"),
  createHousehold: (name: string) =>
    request<import("@/types/ambient").Household>("/api/v1/households", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),
  addHouseholdMember: (householdId: number, email: string, role: "admin" | "member" | "guest") =>
    request<import("@/types/ambient").Household>(`/api/v1/households/${householdId}/members`, {
      method: "POST",
      body: JSON.stringify({ email, role }),
    }),
  removeHouseholdMember: (householdId: number, memberId: number) =>
    request<void>(`/api/v1/households/${householdId}/members/${memberId}`, { method: "DELETE" }),
  shareRoomWithHousehold: (householdId: number, roomId: number) =>
    request<import("@/types/ambient").Household>(`/api/v1/households/${householdId}/rooms/${roomId}`, {
      method: "POST",
    }),

  // Universal Hardware Integrations (Parts 2-8)
  getHardwareCatalog: () =>
    request<{
      protocols: Array<{
        protocol: string;
        name: string;
        category: string;
        requires_gateway: boolean;
        fields: Array<{
          key: string;
          label: string;
          type: string;
          required?: boolean;
          default?: string | number | boolean;
          placeholder?: string;
          options?: string[];
        }>;
      }>;
      custom_drivers: Array<{
        driver_id: string;
        name: string;
        protocol: string;
        version: string;
        manufacturer: string;
        description: string;
        supported_capabilities: string[];
      }>;
      capabilities: Array<{
        id: string;
        supported_commands: string[];
        state_keys: string[];
        high_risk_commands: string[];
        description: string;
      }>;
    }>("/api/v1/hardware/catalog"),
  getHardwareDashboard: () =>
    request<{
      total_integrations: number;
      connected_integrations: number;
      total_devices: number;
      online_devices: number;
      offline_devices: number;
      failed_commands_recent: number;
      integrations: Array<{
        id: number;
        name: string;
        protocol: string;
        driver_id?: string | null;
        config: Record<string, unknown>;
        has_secrets: boolean;
        status: string;
        health_status: string;
        last_error?: string | null;
        last_synced_at?: string | null;
      }>;
    }>("/api/v1/hardware/dashboard"),
  createHardwareIntegration: (payload: {
    name: string;
    protocol: string;
    driver_id?: string | null;
    config: Record<string, unknown>;
  }) =>
    request<{
      id: number;
      name: string;
      protocol: string;
      status: string;
      health_status: string;
    }>("/api/v1/hardware/integrations", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  testHardwareIntegration: (id: number) =>
    request<{
      integration: { id: number; status: string; health_status: string; last_error?: string | null };
      health: { connected: boolean; circuit_state: string; failure_count: number; last_error?: string | null };
    }>(`/api/v1/hardware/integrations/${id}/test`, { method: "POST" }),
  discoverHardwareDevices: (id: number) =>
    request<{
      integration_id: number;
      protocol: string;
      count: number;
      devices: Array<{
        native_device_id: string;
        name: string;
        device_type: string;
        protocol: string;
        manufacturer: string;
        model: string;
        firmware_version: string;
        capabilities: string[];
        is_online: boolean;
      }>;
    }>(`/api/v1/hardware/integrations/${id}/discover`, { method: "POST" }),
  registerDiscoveredDevice: (
    integrationId: number,
    payload: {
      room_id: number;
      native_device_id: string;
      name: string;
      device_type: string;
      manufacturer: string;
      model: string;
      firmware_version: string;
      capabilities: string[];
    }
  ) =>
    request<{ id: number; name: string; capabilities: string[] }>(
      `/api/v1/hardware/integrations/${integrationId}/register-device`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  deleteHardwareIntegration: (id: number) =>
    request<void>(`/api/v1/hardware/integrations/${id}`, { method: "DELETE" }),
  listHardwareCommands: (limit = 20) =>
    request<
      Array<{
        id: number;
        command_uuid: string;
        device_id: number;
        action: string;
        status: string;
        acknowledged: boolean;
        authorization_result: string;
        failure_reason?: string | null;
        duration_ms: number;
        created_at: string;
      }>
    >(`/api/v1/hardware/commands?limit=${limit}`),
};
