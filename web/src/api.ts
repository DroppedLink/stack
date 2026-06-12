import type { ModelInfo, SystemStatus, EvaluateResponse, PlanResponse, VoicePreset, GenerationRecord, PronunciationEntry, VllmStats, RequestLogEntry, MusicConfig, MusicPreset, MusicGeneration, MusicSample, LoRAModel, ActivityEntry, Template, ConfigResponse, ConfigUpdateRequest, Conversation, ConversationMessage, VoiceConversationResponse, ImageConfig, ImageGeneration, ImagePreset, ImageHistoryQueryParams, VoiceBatchJob, DialoguePreview, AmbientTrack, BatchResult, ScheduledResult } from './types';

const BASE = '/api/v1';

export async function request<T>(path: string, options?: RequestInit, timeout: number = 30_000): Promise<T> {
  const MAX_RETRIES = 2;
  let lastError: any;

  for (let attempt = 0; attempt <= MAX_RETRIES; attempt++) {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), timeout);
    try {
      const resp = await fetch(`${BASE}${path}`, {
        ...options,
        signal: controller.signal,
      });
      if (!resp.ok) {
        const body = await resp.json().catch(() => ({ detail: resp.statusText }));
        // Only retry on 5xx errors
        if (resp.status >= 500 && attempt < MAX_RETRIES) {
          lastError = body;
          await new Promise((r) => setTimeout(r, 1000));
          continue;
        }
        throw body;
      }
      return resp.json();
    } catch (e: any) {
      // Retry on network errors (TypeError) or abort (timeout), but not on 4xx
      if ((e instanceof TypeError || (e instanceof DOMException && e.name === 'AbortError')) && attempt < MAX_RETRIES) {
        lastError = e;
        await new Promise((r) => setTimeout(r, 1000));
        continue;
      }
      if (lastError && attempt === MAX_RETRIES) throw lastError;
      throw e;
    } finally {
      clearTimeout(timeoutId);
    }
  }
  throw lastError;
}

async function requestBlob(path: string, options?: RequestInit): Promise<{ blob: Blob; headers: Headers }> {
  const resp = await fetch(`${BASE}${path}`, options);
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({ detail: resp.statusText }));
    throw body;
  }
  return { blob: await resp.blob(), headers: resp.headers };
}

export const api = {
  getSystemStatus: () => request<SystemStatus>('/system/status'),
  listModels: () => request<ModelInfo[]>('/models'),
  getModel: (id: string) => request<ModelInfo>(`/models/${id}`),
  startModel: (id: string) => request<{ status: string; model: ModelInfo }>(`/models/${id}/start`, { method: 'POST' }),
  stopModel: (id: string) => request<{ status: string }>(`/models/${id}/stop`, { method: 'POST' }),
  restartModel: (id: string) => request<{ status: string; model: ModelInfo }>(`/models/${id}/restart`, { method: 'POST' }),
  evaluate: (modelId: string) => request<EvaluateResponse>('/evaluate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model_id: modelId }),
  }),
  createPlan: (actions: { action: string; model_id: string }[]) => request<PlanResponse>('/plan', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ actions }),
  }),
  executePlan: (planId: string) => request<{ plan_id: string; results: any[] }>('/execute', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ plan_id: planId }),
  }),
  triggerScan: () => request<{ scanned: number; models: string[] }>('/registry/scan', { method: 'POST' }),

  // LLM Stats & Request Log
  getVllmStats: (modelId: string) => request<VllmStats | null>(`/models/${modelId}/vllm-stats`),
  getRequestLog: (modelId: string) => request<RequestLogEntry[]>(`/models/${modelId}/request-log`),

  // Voice
  listVoicePresets: () => request<VoicePreset[]>('/voice/presets'),
  getVoicePresetAudio: (id: string) => requestBlob(`/voice/presets/${id}/audio`),
  createVoicePreset: (data: FormData) => request<{ status: string; preset: VoicePreset }>(`/voice/presets`, { method: 'POST', body: data }),
  deleteVoicePreset: (id: string) => request<{ status: string }>(`/voice/presets/${id}`, { method: 'DELETE' }),
  updateVoicePreset: (id: string, data: FormData) => request<{ status: string; preset: VoicePreset }>(`/voice/presets/${id}`, { method: 'PATCH', body: data }),
  transcribe: (data: FormData) => request<{ text: string }>('/voice/transcribe', { method: 'POST', body: data }),
  synthesize: (data: FormData) => requestBlob('/voice/synthesize', { method: 'POST', body: data }),
  voiceConversation: (data: FormData) => request<VoiceConversationResponse>('/voice/conversation', { method: 'POST', body: data }, 120_000),

  // Generation History
  listHistory: (starred?: boolean) => request<GenerationRecord[]>(`/voice/history${starred ? '?starred=true' : ''}`),
  getHistoryAudio: (id: string) => requestBlob(`/voice/history/${id}/audio`),
  updateHistory: (id: string, data: { starred?: boolean; tags?: string[] }) => request<{ status: string }>(`/voice/history/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  }),
  deleteHistory: (id: string) => request<{ status: string }>(`/voice/history/${id}`, { method: 'DELETE' }),
  regenerateHistory: (id: string) => request<{ status: string; generation: GenerationRecord }>(`/voice/history/${id}/regenerate`, { method: 'POST' }),

  // Pronunciation Dictionary
  listPronunciations: () => request<PronunciationEntry[]>('/voice/pronunciations'),
  addPronunciation: (data: FormData) => request<{ status: string; entry: PronunciationEntry }>('/voice/pronunciations', { method: 'POST', body: data }),
  updatePronunciation: (id: string, data: FormData) => request<{ status: string; entry: PronunciationEntry }>(`/voice/pronunciations/${id}`, { method: 'PATCH', body: data }),
  deletePronunciation: (id: string) => request<{ status: string }>(`/voice/pronunciations/${id}`, { method: 'DELETE' }),

  // Music
  listMusicPresets: () => request<MusicPreset[]>('/music/presets'),
  createMusicPreset: (data: { name: string; config: MusicConfig }) =>
    request<{ status: string; preset: MusicPreset }>('/music/presets', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  updateMusicPreset: (id: string, data: { name?: string; config?: MusicConfig }) =>
    request<{ status: string; preset: MusicPreset }>(`/music/presets/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  deleteMusicPreset: (id: string) =>
    request<{ status: string }>(`/music/presets/${id}`, { method: 'DELETE' }),
  generateMusic: (config: MusicConfig) =>
    request<{ status: string; id: string; auto_started?: string }>('/music/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config }),
    }),
  getMusicGeneration: (id: string) =>
    request<MusicGeneration>(`/music/generate/${id}`),
  getMusicGenerationAudio: (id: string, format?: string) =>
    requestBlob(`/music/generate/${id}/audio${format ? '?output_format=' + format : ''}`),
  fetchLoRAs: () =>
    request<LoRAModel[]>('/music/loras'),

  // Music Library
  listMusicHistory: (params?: { starred?: boolean; search?: string; genre?: string }) => {
    const searchParams = new URLSearchParams();
    if (params?.starred) searchParams.set('starred', 'true');
    if (params?.search) searchParams.set('search', params.search);
    if (params?.genre) searchParams.set('genre', params.genre);
    const qs = searchParams.toString();
    return request<MusicGeneration[]>(`/music/history${qs ? '?' + qs : ''}`);
  },
  deleteMusicHistory: (id: string) =>
    request<{ status: string }>(`/music/history/${id}`, { method: 'DELETE' }),
  updateMusicHistory: (id: string, data: { starred?: boolean; tags?: string[] }) =>
    request<{ status: string }>(`/music/history/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  listMusicSamples: () =>
    request<MusicSample[]>('/music/samples'),
  uploadMusicSample: (data: FormData) =>
    request<{ status: string; sample: MusicSample }>('/music/samples', { method: 'POST', body: data }),
  deleteMusicSample: (id: string) =>
    request<{ status: string }>(`/music/samples/${id}`, { method: 'DELETE' }),

  // Image
  generateImage: (config: ImageConfig) =>
    request<{ status: string; id: string; auto_started?: string }>('/image/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config }),
    }),
  getImageGeneration: (id: string) =>
    request<ImageGeneration>(`/image/generate/${id}`),
  getImageFileUrl: (id: string, index: number, format?: string) =>
    `/api/v1/image/generate/${id}/image/${index}${format ? '?output_format=' + format : ''}`,
  getImageThumbnailUrl: (id: string, index: number) =>
    `/api/v1/image/generate/${id}/thumbnail/${index}`,
  listImageHistory: (params?: ImageHistoryQueryParams) => {
    const searchParams = new URLSearchParams();
    if (params?.search) searchParams.set('search', params.search);
    if (params?.width) searchParams.set('width', String(params.width));
    if (params?.height) searchParams.set('height', String(params.height));
    if (params?.starred) searchParams.set('starred', 'true');
    if (params?.date_from) searchParams.set('date_from', params.date_from);
    if (params?.date_to) searchParams.set('date_to', params.date_to);
    if (params?.status) searchParams.set('status', params.status);
    if (params?.limit) searchParams.set('limit', String(params.limit));
    if (params?.offset) searchParams.set('offset', String(params.offset));
    const qs = searchParams.toString();
    return request<ImageGeneration[]>(`/image/history${qs ? '?' + qs : ''}`);
  },
  updateImageHistory: (id: string, data: { starred?: boolean; tags?: string[] }) =>
    request<{ status: string }>(`/image/history/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  deleteImageHistory: (id: string) =>
    request<{ status: string }>(`/image/history/${id}`, { method: 'DELETE' }),
  listImagePresets: () =>
    request<ImagePreset[]>('/image/presets'),
  createImagePreset: (name: string, config: ImageConfig) =>
    request<{ status: string; preset: ImagePreset }>('/image/presets', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, config }),
    }),
  deleteImagePreset: (id: string) =>
    request<{ status: string }>(`/image/presets/${id}`, { method: 'DELETE' }),
  listImageLoras: () =>
    request<LoRAModel[]>('/image/loras'),


  // Templates
  getTemplates: (category?: string) =>
    request<Template[]>(`/templates${category ? '?category=' + category : ''}`),
  createTemplate: (data: { name: string; category: string; description?: string; config: string }) =>
    request<Template>('/templates', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  updateTemplate: (id: string, data: { name?: string; category?: string; description?: string; config?: string }) =>
    request<Template>(`/templates/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  deleteTemplate: (id: string) =>
    request<{ status: string }>(`/templates/${id}`, { method: 'DELETE' }),
  useTemplate: (id: string) =>
    request<Template>(`/templates/${id}/use`, { method: 'POST' }),
  pinTemplate: (id: string) =>
    request<Template>(`/templates/${id}/pin`, { method: 'POST' }),

  // Activity Timeline
  getActivities: (params?: { limit?: number; offset?: number; type?: string }) =>
    request<ActivityEntry[]>(`/system/activities${params ? '?' + new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])
    ).toString() : ''}`),

  // Config Management
  getConfig: () =>
    request<ConfigResponse>('/system/config'),
  updateConfig: (data: ConfigUpdateRequest) =>
    request<{ status: string; config: ConfigResponse }>('/system/config', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  reloadConfig: () =>
    request<{ status: string; config: ConfigResponse }>('/system/config/reload', {
      method: 'POST',
    }),

  listConversations: (category?: string) =>
    request<Conversation[]>(`/conversations${category ? '?category=' + category : ''}`),
  createConversation: (id: string, title: string, category: string) =>
    request<Conversation>('/conversations', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id, title, category }),
    }),
  getConversation: (id: string) =>
    request<Conversation>(`/conversations/${id}`),
  deleteConversation: (id: string) =>
    request<{ status: string }>(`/conversations/${id}`, { method: 'DELETE' }),
  saveMessage: (conversationId: string, role: string, content: string, reasoning?: string, audioUrl?: string) =>
    request<ConversationMessage>(`/conversations/${conversationId}/messages`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ role, content, reasoning: reasoning || null, audio_url: audioUrl || null }),
    }),

  // --- Voice: Batch ---

  startVoiceBatch: (texts: string[], presetId?: string | null) =>
    request<{ job_id: string; total: number }>('/voice/batch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ texts, preset_id: presetId || null }),
    }),
  getVoiceBatchStatus: (jobId: string) =>
    request<VoiceBatchJob>(`/voice/batch/${jobId}`),
  downloadVoiceBatch: (jobId: string) =>
    requestBlob(`/voice/batch/${jobId}/download`),

  // --- Voice: Compare ---

  compareVoice: (presetId: string, text: string) => {
    const fd = new FormData();
    fd.append('text', text);
    return requestBlob(`/voice/compare/${presetId}`, { method: 'POST', body: fd });
  },

  // --- Voice: Dialogue ---

  previewDialogue: (script: string, speakerPresets: Record<string, string>) =>
    request<DialoguePreview>('/voice/dialogue/preview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ script, speaker_presets: speakerPresets }),
    }),
  synthesizeDialogue: (script: string, speakerPresets: Record<string, string>) =>
    requestBlob('/voice/dialogue', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ script, speaker_presets: speakerPresets }),
    }),

  // --- Voice: Ambient & Mix ---

  listAmbientTracks: () =>
    request<AmbientTrack[]>('/voice/ambient'),
  mixVoiceWithAmbient: (voiceAudio: Blob, ambientTrackId: string, bgVolume: number, ducking: boolean) => {
    const fd = new FormData();
    fd.append('voice_audio', voiceAudio);
    fd.append('ambient_track_id', ambientTrackId);
    fd.append('bg_volume', String(bgVolume));
    fd.append('ducking', String(ducking));
    return requestBlob('/voice/mix', { method: 'POST', body: fd });
  },

  // --- Voice: Markup Synthesis ---

  synthesizeMarkup: (data: FormData) =>
    requestBlob('/voice/synthesize/markup', { method: 'POST', body: data }),

  // --- Voice: HTTP Streaming Synthesis ---
  // Returns raw Response for ReadableStream consumption — not via request() since it streams binary.

  synthesizeStream: (data: FormData) =>
    fetch(`${BASE}/voice/synthesize/stream`, { method: 'POST', body: data }),

  // --- Music: Batch ---

  generateMusicBatch: (configs: MusicConfig[]) =>
    request<BatchResult>('/music/generate/batch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(configs.map(config => ({ config }))),
    }),

  // --- Music: Scheduled ---

  scheduleMusicGeneration: (config: MusicConfig, scheduledFor: string) =>
    request<ScheduledResult>(`/music/generate/scheduled?scheduled_for=${encodeURIComponent(scheduledFor)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config }),
    }),

  // --- Music: Waveform ---

  getMusicWaveformUrl: (genId: string) =>
    `${BASE}/music/generate/${genId}/waveform`,

  // --- Image: Batch ---

  generateImageBatch: (configs: ImageConfig[]) =>
    request<BatchResult>('/image/generate/batch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(configs.map(config => ({ config }))),
    }),

  // --- Image: Scheduled ---

  scheduleImageGeneration: (config: ImageConfig, scheduledFor: string) =>
    request<ScheduledResult>(`/image/generate/scheduled?scheduled_for=${encodeURIComponent(scheduledFor)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config }),
    }),

  // --- Image: Preset Update ---

  updateImagePreset: (id: string, data: { name?: string; config?: ImageConfig }) =>
    request<{ status: string; preset: ImagePreset }>(`/image/presets/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),

  // --- Services: Health ---

  getServiceHealth: (serviceId: string) =>
    request<{ status: string; healthy: boolean }>(`/services/${serviceId}/health`),
};
