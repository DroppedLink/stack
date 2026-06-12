export type ModelType = 'llm' | 'image_gen' | 'voice' | 'multimodal';
export type Backend = 'vllm' | 'llamacpp' | 'comfyui' | 'diffusers' | 'whisper' | 'custom';
export type ModelStatus = 'available' | 'loading' | 'running' | 'error';

export interface ModelInfo {
  id: string;
  name: string;
  type: ModelType;
  path: string;
  backend: Backend;
  size_disk: number;
  estimated_vram: number;
  quantization: string;
  parameters: string;
  status: ModelStatus;
  endpoint: string;
  priority: number;
  capabilities: string[];
}

export interface MemoryState {
  total_gb: number;
  available_gb: number;
  used_by_models_gb: number;
  system_reserved_gb: number;
  usable_pool_gb: number;
}

export interface RunningModel {
  id: string;
  type: string;
  memory_used_gb: number;
  endpoint: string;
  uptime_seconds: number;
  requests_served: number;
}

export interface HardwareInfo {
  gpu: string;
  compute_capability: string;
  cuda_version: string;
  cpu_cores: number;
  architecture: string;
}

export interface Capabilities {
  chat_completion: boolean;
  image_generation: boolean;
  speech_to_text: boolean;
  text_to_speech: boolean;
  voice_cloning: boolean;
  vision: boolean;
}

export interface SystemStatus {
  memory: MemoryState;
  running_models: RunningModel[];
  capabilities: Capabilities;
  hardware: HardwareInfo;
  models?: ModelInfo[];
}

export interface EvaluateResponse {
  feasible: boolean;
  required_memory_gb: number;
  available_memory_gb: number;
  conflicts: { model_id: string; memory_reclaim_gb: number; priority: number }[];
  alternatives: { model_id: string; required_memory_gb: number; feasible: boolean; note: string }[];
}

export interface PlanResponse {
  plan_id: string;
  actions: { action: string; model_id: string }[];
  feasible: boolean;
  required_memory_gb: number;
  available_memory_gb: number;
}

export interface VoicePreset {
  id: string;
  name: string;
  description: string;
  gender: string;
  accent: string;
  ref_text: string;
  file: string;
}

export interface GenerationRecord {
  id: string;
  text: string;
  preset_id: string | null;
  ref_text: string;
  params: Record<string, any>;
  audio_path: string | null;
  created_at: string;
  starred: boolean;
  duration_seconds: number;
  tags: string[];
}

export interface VoiceConversationResponse {
  transcription: string;
  response?: string;
  audio_base64?: string;
  audio_format?: string;
  error?: string;
}

export interface PronunciationEntry {
  id: string;
  word: string;
  replacement: string;
  description: string;
  created_at: string;
}

export interface VllmStats {
  requests_running: number;
  requests_waiting: number;
  requests_preempted: number;
  requests_completed_total: number;
  prompt_tokens_total: number;
  generation_tokens_total: number;
  kv_cache_usage_percent: number;
  gpu_memory_bytes: number;
  avg_ttft_seconds: number;
  avg_e2e_seconds: number;
  fetched_at: number;
}

export interface RequestLogEntry {
  timestamp: number;
  mode: string;
  prompt_preview: string;
  response_preview: string;
  prompt_tokens: number;
  completion_tokens: number;
  latency_ms: number;
  status: string;
  error_message: string;
}

export interface MusicConfig {
  title: string;
  lyrics: string;
  caption: string;
  genre: string;
  sub_style: string;
  tempo: string;
  mood: string;
  instrumentation: string;
  vocal_description: string;
  duration: number;
  language: string;
  key: string;
  time_signature: string;
  instrumental: boolean;
  inference_steps: number;
  guidance_scale: number;
  negative_prompt: string;
  solver: string;
  bitrate: string;
  lora_name: string;
  lora_strength: number;
  output_format?: 'wav' | 'mp3' | 'ogg' | 'flac';
  scheduled_for?: string; // ISO 8601 datetime string for scheduled generation
  seed?: number | null;
  fade_in?: number;
  fade_out?: number;
}

export interface LoRAModel {
  name: string;
  display_name: string;
  trigger_words: string;
  strength: number;
  size_mb: number;
  description: string;
}

export interface MusicPreset {
  id: string;
  name: string;
  config: MusicConfig;
  created_at: string;
  updated_at: string;
}

export interface MusicGeneration {
  id: string;
  config: MusicConfig;
  audio_path: string | null;
  waveform_path?: string | null;
  status: string;
  created_at: string;
  starred: boolean;
  tags: string[];
  queue_position?: number;
  queue_eta_seconds?: number;
  generation_time_seconds?: number;
  scheduled_for?: string;
}

export interface MusicHistoryQueryParams {
  search?: string;
  genre?: string;
  starred?: boolean;
  tags?: string[];
  date_from?: string;
  date_to?: string;
  limit?: number;
  offset?: number;
}

export interface ImageConfig {
  prompt: string;
  negative_prompt: string;
  width: number;
  height: number;
  num_inference_steps: number;
  guidance_scale: number;
  seed: number | null;
  num_images: number;
  lora_name: string;
  lora_strength: number;
  output_format: 'png' | 'jpeg' | 'webp';
  scheduler: string;
}

export interface ImageGeneration {
  id: string;
  config: ImageConfig;
  image_paths: string[];
  status: string;
  created_at: string;
  starred: boolean;
  tags: string[];
  generation_time_seconds: number;
  scheduled_for: string | null;
}

export interface ImagePreset {
  id: string;
  name: string;
  config: ImageConfig;
  created_at: string;
  updated_at: string;
}

export interface ImageHistoryQueryParams {
  search?: string;
  width?: number;
  height?: number;
  starred?: boolean;
  date_from?: string;
  date_to?: string;
  status?: string;
  limit?: number;
  offset?: number;
}

export interface MusicConfigCard {
  id: string;
  config: MusicConfig;
  source: 'llm' | 'manual' | 'cloned';
  selected: boolean;
  generating: boolean;
  generationId: string | null;
  editing: boolean;
  error?: string;
}

export interface MusicSample {
  id: string;
  name: string;
  filename: string;
  created_at: string;
}

export interface ActivityEntry {
  id: string;
  timestamp: string;
  type: string;
  title: string;
  description: string | null;
  service_id: string | null;
  status: string;
  metadata: Record<string, any> | null;
}

export interface Template {
  id: string;
  name: string;
  category: 'chat' | 'music' | 'voice';
  description: string;
  config: string;
  created_at: string;
  updated_at: string;
  usage_count: number;
  pinned: boolean;
}

// --- Config Management ---

export interface ConfigMemory {
  system_reserved_gb: number;
  stack_overhead_gb: number;
  scan_interval_s: number;
}

export interface ConfigRegistry {
  watched_paths: string[];
  scan_interval_s: number;
}

export interface ConfigService {
  id: string;
  name: string;
  type: string;
  backend: string;
  runner: string;
  model_name: string;
  estimated_vram_gb: number;
  priority: number;
  capabilities: string[];
  note: string;
  env: Record<string, string> | null;
  port: number;
}

export interface ConfigResponse {
  server: Record<string, unknown>;
  memory: ConfigMemory;
  registry: ConfigRegistry;
  model_defaults: Record<string, unknown>;
  model_overrides: Record<string, unknown>;
  builtin_services: ConfigService[];
  api_keys: string[];
}

export interface ConfigUpdateRequest {
  memory?: ConfigMemory;
  registry?: ConfigRegistry;
  builtin_services?: ConfigService[];
}

export interface Conversation {
  id: string;
  title: string;
  category: string;
  created_at: string;
  updated_at: string;
  messages?: ConversationMessage[];
}

export interface ConversationMessage {
  id: number;
  role: string;
  content: string;
  reasoning: string | null;
  audio_url: string | null;
  created_at: string;
}

// --- Voice Batch / Dialogue / Ambient ---

export interface VoiceBatchJob {
  id: string;
  status: string;
  total: number;
  completed: number;
  error: string | null;
}

export interface DialogueLine {
  speaker: string;
  text: string;
}

export interface DialoguePreview {
  speakers: string[];
  line_count: number;
  lines: DialogueLine[];
}

export interface AmbientTrack {
  id: string;
  name: string;
  category: string;
  duration_seconds: number;
}

// --- Batch & Scheduled Results (shared by music and image) ---

export interface BatchResult {
  batch_id: string;
  generations: { id: string; status: string }[];
}

export interface ScheduledResult {
  id: string;
  status: "scheduled";
  scheduled_for: string;
  delay_seconds: number;
}

