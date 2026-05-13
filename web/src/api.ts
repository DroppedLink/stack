import type { ModelInfo, SystemStatus, EvaluateResponse, PlanResponse, VoicePreset, GenerationRecord, PronunciationEntry, VllmStats, RequestLogEntry, MusicConfig, MusicPreset, MusicGeneration } from './types';

const BASE = '/api/v1';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const resp = await fetch(`${BASE}${path}`, options);
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({ detail: resp.statusText }));
    throw body;
  }
  return resp.json();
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
    request<{ status: string; id: string }>('/music/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config }),
    }),
  getMusicGeneration: (id: string) =>
    request<MusicGeneration>(`/music/generate/${id}`),
  getMusicGenerationAudio: (id: string) =>
    requestBlob(`/music/generate/${id}/audio`),
};
