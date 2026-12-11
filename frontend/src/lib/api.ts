import type {
  AIChatResult,
  AICommandResponse,
  AIProviderStatusReport,
  AutomationExecution,
  AutomationRule,
  Device,
  DeviceEvent,
  EnergyInsights,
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
};
