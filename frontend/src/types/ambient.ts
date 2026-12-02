export interface User {
  id: number;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface Room {
  id: number;
  user_id: number;
  name: string;
  floor: string;
  room_type: string;
  target_temperature: number;
  is_occupied: boolean;
  created_at: string;
}

export interface Device {
  id: number;
  room_id: number;
  name: string;
  device_type: string;
  protocol: string;
  hardware_id: string;
  mqtt_topic: string | null;
  is_online: boolean;
  is_on: boolean;
  state_payload: Record<string, unknown>;
  power_watts: number;
  manual_override_until: string | null;
  last_seen_at: string;
  created_at: string;
  updated_at: string;
}

export interface DeviceEvent {
  id: number;
  device_id: number;
  event_type: string;
  source: string;
  previous_state: Record<string, unknown>;
  new_state: Record<string, unknown>;
  created_at: string;
}

export interface Sensor {
  id: number;
  room_id: number;
  device_id: number | null;
  name: string;
  sensor_type: string;
  unit: string;
  hardware_id: string;
  mqtt_topic: string | null;
  current_value: number;
  is_online: boolean;
  last_reading_at: string;
  created_at: string;
}

export interface SensorReading {
  id: number;
  sensor_id: number;
  value: number;
  raw_payload: Record<string, unknown>;
  recorded_at: string;
}

export interface AutomationRule {
  id: number;
  user_id: number;
  name: string;
  description: string;
  is_enabled: boolean;
  trigger_type: string;
  conditions: Array<Record<string, unknown>>;
  actions: Array<Record<string, unknown>>;
  cooldown_seconds: number;
  priority: number;
  respect_manual_override: boolean;
  last_triggered_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AutomationExecution {
  id: number;
  rule_id: number;
  status: string;
  trigger_context: Record<string, unknown>;
  actions_taken: Array<Record<string, unknown>>;
  error_message: string | null;
  executed_at: string;
}

export interface NotificationItem {
  id: number;
  user_id: number;
  category: string;
  severity: string;
  title: string;
  message: string;
  is_read: boolean;
  source_agent: string;
  created_at: string;
}

export interface AICommandResponse {
  id: number;
  command_text: string;
  input_mode: string;
  intent: string;
  agents_invoked: string[];
  plan_summary: string;
  response_text: string;
  actions_executed: Array<Record<string, unknown>>;
  used_llm: boolean;
  latency_ms: number;
  created_at: string;
}

export interface EnergyInsights {
  agent: string;
  total_power_watts: number;
  active_devices: number;
  estimated_daily_kwh: number;
  potential_savings_watts: number;
  recommendations: Array<{
    device_id: number;
    device_name: string;
    room_name: string;
    issue: string;
    action: string;
    savings_watts: number;
  }>;
}

export interface SafetyInsights {
  agent: string;
  overall_status: "nominal" | "warning" | "critical";
  alert_count: number;
  alerts: Array<{
    severity: string;
    room: string;
    source: string;
    message: string;
  }>;
}

export interface WeatherInfo {
  provider: string;
  temperature_c: number;
  humidity_pct: number;
  condition: string;
  wind_kph: number;
  live: boolean;
}

export interface SimulatorStatus {
  enabled: boolean;
  tick_seconds: number;
  tick_count: number;
  last_tick_at: string | null;
  active_overrides: Record<string, number>;
}

export interface SystemHealth {
  status: string;
  environment: string;
  services: Record<string, string>;
  websocket_clients: number;
  voice_websocket_clients?: number;
}

export interface VoicePreference {
  user_id: number;
  preferred_language: string;
  dialect_hint: string;
  operating_mode: "hybrid" | "local" | "cloud";
  wake_word: string;
  tts_voice: string;
  store_audio_samples: boolean;
  consent_for_dataset: boolean;
  updated_at: string;
}

export interface VoiceLanguageEntry {
  code: string;
  name: string;
  native_name: string;
  scripts: string[];
  stage1_status: "active" | "planned";
  asr_support: string;
  code_switching_with_en: boolean;
}

export interface VoiceTranscribeResult {
  session_uuid: string | null;
  vad_speech_detected: boolean;
  speech_ratio: number;
  duration_seconds: number;
  asr_provider: string;
  asr_status: string;
  raw_transcript: string;
  normalized_transcript: string;
  wake_word_detected: boolean;
  command_text: string;
  detected_language: string;
  code_switched: boolean;
  script_type: string;
  dialect_hint: string;
  audio_retained: boolean;
  latency_ms: number;
}

export interface VoiceChatResult {
  session_uuid: string;
  turn_id: number;
  user_utterance: string;
  normalized_utterance: string;
  detected_language: string;
  response_language: string;
  code_switched: boolean;
  wake_word_detected: boolean;
  intent: string;
  resolved_context: Record<string, unknown>;
  actions_executed: Array<{
    device_id: number;
    device_name: string;
    room_id: number;
    device_type: string;
    is_on: boolean;
    state_payload?: Record<string, unknown>;
  }>;
  assistant_reply: string;
  llm_provider: string;
  used_remote_llm: boolean;
  tts_provider: string;
  tts_audio_base64: string | null;
  tts_mime_type: string | null;
  audio_retained: boolean;
  latency_ms: number;
  created_at: string;
}
