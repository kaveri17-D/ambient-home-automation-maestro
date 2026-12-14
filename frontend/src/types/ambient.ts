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

export interface GoogleAuthStatus {
  enabled: boolean;
  client_configured: boolean;
  redirect_uri: string;
  scopes: string[];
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
  tool_calls?: Array<{
    id: string;
    name: string;
    arguments?: Record<string, unknown>;
  }>;
  tool_execution_results?: Array<{
    tool_call_id: string;
    name: string;
    status: string;
    data?: Record<string, unknown>;
    error?: string | null;
  }>;
  assistant_reply: string;
  llm_provider: string;
  model_used?: string;
  used_remote_llm: boolean;
  clarification_required?: boolean;
  confirmation_required?: boolean;
  tts_provider: string;
  tts_audio_base64: string | null;
  tts_mime_type: string | null;
  audio_retained: boolean;
  latency_ms: number;
  created_at: string;
}

export interface AIChatResult {
  response_text: string;
  detected_language: string;
  response_language: string;
  code_switched: boolean;
  provider_used: string;
  model_used: string;
  used_remote_llm: boolean;
  intent: string;
  tool_calls: Array<{ id: string; name: string; arguments?: Record<string, unknown> }>;
  tool_execution_results: Array<{
    tool_call_id: string;
    name: string;
    status: string;
    data?: Record<string, unknown>;
    error?: string | null;
  }>;
  actions_executed: VoiceChatResult["actions_executed"];
  clarification_required: boolean;
  confirmation_required: boolean;
  session_id: string;
  turn_id: number;
  latency_ms: number;
  tts_provider: string;
  tts_audio_base64: string | null;
  tts_mime_type: string | null;
  created_at: string;
}

export interface AIProviderStatusReport {
  primary_provider: string;
  fallback_provider: string;
  local_provider: string;
  local_model?: string;
  cloud_model?: string;
  cloud_fallback_enabled?: boolean;
  allow_paid_models: boolean;
  request_timeout_seconds: number;
  ollama_timeout_seconds?: number;
  providers: Record<
    string,
    {
      configured?: boolean;
      available?: boolean;
      model?: string;
      model_pulled?: boolean;
      reason?: string;
    }
  >;
  usage: {
    date_utc: string;
    daily_request_limit: number;
    remote_requests_today: number;
    remaining_budget_today: number;
    last_provider?: string | null;
    last_model?: string | null;
  };
}

export interface VoiceTurnRecord {
  id: number;
  session_id: number;
  user_id: number;
  user_utterance: string;
  normalized_utterance: string;
  detected_language: string;
  response_language: string;
  code_switched: boolean;
  wake_word_detected: boolean;
  intent: string;
  resolved_context: Record<string, unknown>;
  actions_executed: VoiceChatResult["actions_executed"];
  assistant_reply: string;
  tts_provider: string;
  latency_ms: number;
  created_at: string;
}

export interface ZivaReminder {
  id: number;
  title: string;
  due_at: string | null;
  notes: string;
  is_completed: boolean;
  created_at: string;
  updated_at: string;
}

export interface ZivaAlarm {
  id: number;
  label: string;
  time_of_day: string;
  days_of_week: string[];
  is_enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface ZivaTimer {
  id: number;
  label: string;
  duration_seconds: number;
  ends_at: string;
  status: "running" | "paused" | "cancelled" | "completed" | string;
  created_at: string;
}

export interface ZivaTask {
  id: number;
  title: string;
  priority: "low" | "medium" | "high" | string;
  due_date: string | null;
  is_completed: boolean;
  created_at: string;
  updated_at: string;
}

export interface CalendarEvent {
  id: number;
  title: string;
  description: string;
  start_at: string;
  end_at: string;
  timezone: string;
  location: string;
  recurrence: string;
  conflicts?: Array<{ id: number; title: string; start_at: string; end_at: string }>;
  created_at: string;
  updated_at: string;
}

export interface ScheduledAction {
  id: number;
  device_id: number | null;
  action_type: string;
  title: string;
  target_payload: Record<string, unknown>;
  recurrence: string;
  cron_time: string | null;
  timezone: string;
  run_at: string;
  status: string;
  last_error: string | null;
  executed_at: string | null;
  created_at: string;
}

export interface UserMemory {
  id: number;
  category: string;
  memory_key: string;
  content: string;
  metadata_json: Record<string, unknown>;
  confidence: number;
  last_accessed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface HouseholdMember {
  id: number;
  household_id: number;
  user_id: number;
  role: "owner" | "admin" | "member" | "guest" | string;
  email: string | null;
  full_name: string | null;
  created_at: string;
}

export interface Household {
  id: number;
  name: string;
  owner_id: number;
  my_role: string;
  members: HouseholdMember[];
  shared_room_ids: number[];
  created_at: string;
}

export interface ProductivityOverview {
  reminders: ZivaReminder[];
  alarms: ZivaAlarm[];
  timers: ZivaTimer[];
  tasks: ZivaTask[];
  calendar_events?: CalendarEvent[];
  scheduled_actions?: ScheduledAction[];
}
