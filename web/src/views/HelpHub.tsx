import { useState, useCallback, useMemo, useRef, useEffect } from 'react';
import { HelpVoice } from './HelpVoice';
import { HelpMusic } from './HelpMusic';
import { HelpImage } from './HelpImage';
import { HelpLLM } from './HelpLLM';

type Section = 'hub' | 'voice' | 'music' | 'image' | 'llm';

const sections: { key: Section; title: string; desc: string; icon: string; color: string; tag: string }[] = [
  {
    key: 'voice',
    title: 'Voice',
    desc: 'Speech-to-text (Whisper), text-to-speech (F5-TTS), voice cloning, voice conversation pipeline, presets, batch synthesis, dialogue generation, and streaming.',
    icon: 'mic',
    color: 'from-amber-500/20 to-orange-500/10 border-amber-500/30',
    tag: 'STT + TTS',
  },
  {
    key: 'music',
    title: 'Music',
    desc: 'Text-to-music generation (ACE-Step 1.5) via REST API, LLM music chat assistant, LoRA style models, presets, history, and samples.',
    icon: 'music',
    color: 'from-violet-500/20 to-purple-500/10 border-violet-500/30',
    tag: 'ACE-Step',
  },
  {
    key: 'image',
    title: 'Image',
    desc: 'Image generation models (Flux, SDXL) managed via Stack. Start/stop lifecycle, Diffusers backend, and inference endpoints.',
    icon: 'image',
    color: 'from-pink-500/20 to-rose-500/10 border-pink-500/30',
    tag: 'Diffusers',
  },
  {
    key: 'llm',
    title: 'LLM',
    desc: 'Large language models served via vLLM with OpenAI-compatible chat/completion APIs. Stack proxy routes for thinking and fast modes. Memory-managed model lifecycle.',
    icon: 'brain',
    color: 'from-blue-500/20 to-cyan-500/10 border-blue-500/30',
    tag: 'vLLM',
  },
];

const iconPaths: Record<string, string> = {
  mic: 'M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3ZM5 10a1 1 0 0 0-2 0 9 9 0 0 0 8 8.94V22h2v-3.06A9 9 0 0 0 21 10a1 1 0 1 0-2 0 7 7 0 0 1-14 0Z',
  music: 'M9 18V5l12-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0Zm12-2a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  image: 'M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm0 0 10 6-10 6',
  brain: 'M12 2a7 7 0 0 0-4.6 12.3A4.98 4.98 0 0 0 7 16.5V18a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2v-1.5c0-1.5-.6-2.8-1.4-3.7A7 7 0 0 0 12 2ZM9 21h6',
};

interface SearchEntry {
  section: Section;
  sectionTitle: string;
  sectionIcon: string;
  sectionColor: string;
  sectionTag: string;
  title: string;
  text: string;
  endpoints: string[];
}

const searchData: SearchEntry[] = [
  {
    section: 'voice',
    sectionTitle: 'Voice',
    sectionIcon: 'mic',
    sectionColor: 'from-amber-500/20 to-orange-500/10 border-amber-500/30',
    sectionTag: 'STT + TTS',
    title: 'Overview',
    text: 'Stack provides two voice services: Whisper STT for speech-to-text and F5-TTS for text-to-speech with voice cloning. Both are managed as builtin services with automatic memory budgeting through the Stack arbiter. Whisper STT large-v3 uses ~3 GB VRAM with CPU int8 quantization. F5-TTS Voice Cloning uses ~6 GB VRAM for zero-shot voice cloning from a short reference clip. Total VRAM required: ~9 GB.',
    endpoints: ['/api/v1/models/whisper-stt/start', '/api/v1/models/f5-tts/start', '/api/v1/system/status'],
  },
  {
    section: 'voice',
    sectionTitle: 'Voice',
    sectionIcon: 'mic',
    sectionColor: 'from-amber-500/20 to-orange-500/10 border-amber-500/30',
    sectionTag: 'STT + TTS',
    title: 'Quick Start',
    text: 'The fastest path from text to speech and back again. Synthesize speech with default voice using /voice/synthesize, transcribe it back using /voice/transcribe, or synthesize with a preset voice.',
    endpoints: ['/voice/synthesize', '/voice/transcribe'],
  },
  {
    section: 'voice',
    sectionTitle: 'Voice',
    sectionIcon: 'mic',
    sectionColor: 'from-amber-500/20 to-orange-500/10 border-amber-500/30',
    sectionTag: 'STT + TTS',
    title: 'Speech-to-Text (Whisper)',
    text: 'Transcribe audio to text using POST /voice/transcribe. Request body is multipart/form-data. Accepts audio files in wav, mp3, webm, flac, ogg formats. Optional language hint parameter (en, es, fr, etc). Response includes text, language, and duration.',
    endpoints: ['POST /voice/transcribe'],
  },
  {
    section: 'voice',
    sectionTitle: 'Voice',
    sectionIcon: 'mic',
    sectionColor: 'from-amber-500/20 to-orange-500/10 border-amber-500/30',
    sectionTag: 'STT + TTS',
    title: 'Text-to-Speech (F5-TTS)',
    text: 'Synthesize speech with optional voice cloning using POST /voice/synthesize. Request body is multipart/form-data. Parameters: text (required), preset_id, ref_audio, ref_text, speed (0.5-2.0), cfg_strength (0.5-5.0), nfe_step (8-64), sway_sampling_coef (-1.0 to 1.0), remove_silence, seed, cross_fade_duration. Response is audio/wav binary with X-Generation-Id header. Also supports markup synthesis with SSML-like control tags: [slow], [fast], [whisper], [break], [pause:2s].',
    endpoints: ['POST /voice/synthesize', 'POST /voice/synthesize/markup'],
  },
  {
    section: 'voice',
    sectionTitle: 'Voice',
    sectionIcon: 'mic',
    sectionColor: 'from-amber-500/20 to-orange-500/10 border-amber-500/30',
    sectionTag: 'STT + TTS',
    title: 'Voice Presets',
    text: 'Presets store a reference audio clip and its text so you can reuse a voice without re-uploading. Create presets with name, audio, ref_text, gender, accent. List with filters for search, emotion, and tags.',
    endpoints: ['GET /voice/presets', 'GET /voice/presets/{id}/audio', 'POST /voice/presets', 'PATCH /voice/presets/{id}', 'DELETE /voice/presets/{id}'],
  },
  {
    section: 'voice',
    sectionTitle: 'Voice',
    sectionIcon: 'mic',
    sectionColor: 'from-amber-500/20 to-orange-500/10 border-amber-500/30',
    sectionTag: 'STT + TTS',
    title: 'Batch Generation',
    text: 'Process many texts in one job. Submit batch with texts array and optional preset_id, speed, nfe_step. Poll for status, then download as ZIP when complete.',
    endpoints: ['POST /voice/batch', 'GET /voice/batch/{job_id}', 'GET /voice/batch/{job_id}/download'],
  },
  {
    section: 'voice',
    sectionTitle: 'Voice',
    sectionIcon: 'mic',
    sectionColor: 'from-amber-500/20 to-orange-500/10 border-amber-500/30',
    sectionTag: 'STT + TTS',
    title: 'Dialogue Generation',
    text: 'Generate multi-speaker dialogue with different voice presets per speaker. Preview a script to parse speakers and lines, then synthesize full dialogue to WAV.',
    endpoints: ['POST /voice/dialogue/preview', 'POST /voice/dialogue'],
  },
  {
    section: 'voice',
    sectionTitle: 'Voice',
    sectionIcon: 'mic',
    sectionColor: 'from-amber-500/20 to-orange-500/10 border-amber-500/30',
    sectionTag: 'STT + TTS',
    title: 'Streaming & WebSocket',
    text: 'For real-time playback, use streaming TTS POST /voice/synthesize/stream or WebSocket endpoint ws://localhost:8080/ws/tts. Send JSON config, receive binary WAV chunks. Final message includes duration and byte count.',
    endpoints: ['POST /voice/synthesize/stream', 'WS /ws/tts'],
  },
  {
    section: 'voice',
    sectionTitle: 'Voice',
    sectionIcon: 'mic',
    sectionColor: 'from-amber-500/20 to-orange-500/10 border-amber-500/30',
    sectionTag: 'STT + TTS',
    title: 'Voice Conversation Pipeline',
    text: 'Full voice-to-voice pipeline: STT → LLM → TTS. Send audio via POST /voice/conversation, get back transcription, LLM response text, and synthesized reply audio (base64 WAV). Supports conversation history, system prompts, and reference voice. Requires both Whisper STT and an LLM to be running.',
    endpoints: ['POST /voice/conversation'],
  },
  {
    section: 'voice',
    sectionTitle: 'Voice',
    sectionIcon: 'mic',
    sectionColor: 'from-amber-500/20 to-orange-500/10 border-amber-500/30',
    sectionTag: 'STT + TTS',
    title: 'External API (for AI agents)',
    text: 'External endpoints accept JSON bodies and require Bearer token auth. Designed for programmatic access by AI agents and integrations. Check STT/TTS health, list presets, JSON-based TTS synthesis without multipart, and transcribe raw audio bytes.',
    endpoints: ['GET /api/v1/voice/external/health', 'GET /api/v1/voice/external/presets', 'POST /api/v1/voice/external/synthesize', 'POST /api/v1/voice/external/transcribe'],
  },
  {
    section: 'voice',
    sectionTitle: 'Voice',
    sectionIcon: 'mic',
    sectionColor: 'from-amber-500/20 to-orange-500/10 border-amber-500/30',
    sectionTag: 'STT + TTS',
    title: 'Full Endpoint Reference',
    text: 'Complete list of voice endpoints: presets CRUD, generation history with star/tag, pronunciation rules, A/B comparison synthesis, ambient background tracks, and voice mixing with ducking support.',
    endpoints: ['GET /voice/presets', 'POST /voice/presets', 'GET /voice/history', 'POST /voice/pronunciations', 'POST /voice/compare/{preset_id}', 'GET /voice/ambient', 'POST /voice/mix'],
  },
  {
    section: 'music',
    sectionTitle: 'Music',
    sectionIcon: 'music',
    sectionColor: 'from-violet-500/20 to-purple-500/10 border-violet-500/30',
    sectionTag: 'ACE-Step',
    title: 'Overview',
    text: 'Music generation powered by ACE-Step 1.5, a diffusion-based music synthesis model. Stack provides a REST API at /api/v1/music/* that wraps ACE-Step with auto-start, status tracking, and file management. Also includes an LLM-powered music chat assistant that helps design songs through conversation. Supports text-to-music, cover generation, track separation, vocal-to-BGM, and repaint. Uses ~13 GB VRAM.',
    endpoints: [],
  },
  {
    section: 'music',
    sectionTitle: 'Music',
    sectionIcon: 'music',
    sectionColor: 'from-violet-500/20 to-purple-500/10 border-violet-500/30',
    sectionTag: 'ACE-Step',
    title: 'Stack Music API',
    text: 'Primary way to generate music programmatically. POST /api/v1/music/generate starts a generation with a rich config object (caption, lyrics, genre, tempo, mood, duration, language, LoRA, etc.). Auto-starts ACE-Step if not running. Poll GET /api/v1/music/generate/{id} for status, then GET audio endpoint for the MP3. Max 2 concurrent generations.',
    endpoints: ['POST /api/v1/music/generate', 'GET /api/v1/music/generate/{id}', 'GET /api/v1/music/generate/{id}/audio'],
  },
  {
    section: 'music',
    sectionTitle: 'Music',
    sectionIcon: 'music',
    sectionColor: 'from-violet-500/20 to-purple-500/10 border-violet-500/30',
    sectionTag: 'ACE-Step',
    title: 'Music Chat Assistant',
    text: 'LLM-powered music production assistant at POST /api/v1/music/chat. Converses naturally about song design, asks clarifying questions, searches the web for lyrics and artist info. Outputs a structured <<CONFIG>> JSON block when ready. SSE streaming response. Supports editing an existing config.',
    endpoints: ['POST /api/v1/music/chat'],
  },
  {
    section: 'music',
    sectionTitle: 'Music',
    sectionIcon: 'music',
    sectionColor: 'from-violet-500/20 to-purple-500/10 border-violet-500/30',
    sectionTag: 'ACE-Step',
    title: 'Presets, History & Samples',
    text: 'Music presets for saving generation configs. Generation history with star/tag support. Audio samples CRUD for managing reference audio. LoRA style models for applying specific musical styles.',
    endpoints: ['GET /api/v1/music/presets', 'GET /api/v1/music/history', 'GET /api/v1/music/samples', 'GET /api/v1/music/loras'],
  },
  {
    section: 'music',
    sectionTitle: 'Music',
    sectionIcon: 'music',
    sectionColor: 'from-violet-500/20 to-purple-500/10 border-violet-500/30',
    sectionTag: 'ACE-Step',
    title: 'Gradio API (Direct Access)',
    text: 'ACE-Step exposes a Gradio API at port 7860 for direct access. Useful for advanced workflows not yet wrapped by Stack. Uses SSE for async operations. Endpoint names and schemas are dynamic — query /gradio_api/info first.',
    endpoints: ['GET /gradio_api/info', 'POST /gradio_api/call/{endpoint}'],
  },
  {
    section: 'image',
    sectionTitle: 'Image',
    sectionIcon: 'image',
    sectionColor: 'from-pink-500/20 to-rose-500/10 border-pink-500/30',
    sectionTag: 'Diffusers',
    title: 'Overview',
    text: 'Image generation powered by Flux Dev (FP8) through the Diffusers backend. Stack provides a complete REST API at /api/v1/image/* for text-to-image generation with LoRA support, multiple output formats (PNG/JPEG/WebP), presets, scheduled generation, batch generation, and persistent history. Auto-starts the model when needed. Model-agnostic design works with SDXL, SD3, etc. Uses ~16 GB VRAM.',
    endpoints: [],
  },
  {
    section: 'image',
    sectionTitle: 'Image',
    sectionIcon: 'image',
    sectionColor: 'from-pink-500/20 to-rose-500/10 border-pink-500/30',
    sectionTag: 'Diffusers',
    title: 'Generation',
    text: 'Submit a POST /api/v1/image/generate with an ImageConfig object (prompt, negative_prompt, width, height, num_inference_steps, guidance_scale, seed, num_images, lora_name, output_format). Auto-starts Flux Dev if not running. Returns generation ID immediately. Poll GET status until completed. Fetch images with format conversion via Pillow. Supports 1-4 images per request. Thumbnails for gallery views.',
    endpoints: ['POST /api/v1/image/generate', 'GET /api/v1/image/generate/{id}', 'GET /api/v1/image/generate/{id}/image/{index}', 'GET /api/v1/image/generate/{id}/thumbnail/{index}'],
  },
  {
    section: 'image',
    sectionTitle: 'Image',
    sectionIcon: 'image',
    sectionColor: 'from-pink-500/20 to-rose-500/10 border-pink-500/30',
    sectionTag: 'Diffusers',
    title: 'Batch & Scheduled Generation',
    text: 'Batch: POST /api/v1/image/generate/batch with up to 10 configs in one request. Each gets its own generation ID. Scheduled: POST /api/v1/image/generate/scheduled with an ISO timestamp in the config. Persisted to DB, survives restarts.',
    endpoints: ['POST /api/v1/image/generate/batch', 'POST /api/v1/image/generate/scheduled'],
  },
  {
    section: 'image',
    sectionTitle: 'Image',
    sectionIcon: 'image',
    sectionColor: 'from-pink-500/20 to-rose-500/10 border-pink-500/30',
    sectionTag: 'Diffusers',
    title: 'Presets & History',
    text: 'CRUD presets for saving generation configs. History with SQL-level filtering by search, width, height, starred, date range, with pagination. Star and tag generations. Delete removes image files too. Config stored as individual columns for efficient filtering.',
    endpoints: ['GET /api/v1/image/presets', 'POST /api/v1/image/presets', 'GET /api/v1/image/history', 'PATCH /api/v1/image/history/{id}', 'DELETE /api/v1/image/history/{id}'],
  },
  {
    section: 'image',
    sectionTitle: 'Image',
    sectionIcon: 'image',
    sectionColor: 'from-pink-500/20 to-rose-500/10 border-pink-500/30',
    sectionTag: 'Diffusers',
    title: 'LoRA Style Models',
    text: 'List available LoRA adapters from model_path/loras/ with optional meta.json support. Each has name, display_name, trigger_words, strength, description. Use lora_name and lora_strength in generation config.',
    endpoints: ['GET /api/v1/image/loras'],
  },
  {
    section: 'image',
    sectionTitle: 'Image',
    sectionIcon: 'image',
    sectionColor: 'from-pink-500/20 to-rose-500/10 border-pink-500/30',
    sectionTag: 'Diffusers',
    title: 'External API (for AI Agents)',
    text: 'External endpoints at /api/v1/image/external/* with JSON bodies and Bearer token auth. Check health, generate, poll status, fetch images, batch generate, list history. Designed for AI agents and integrations.',
    endpoints: ['GET /api/v1/image/external/health', 'POST /api/v1/image/external/generate', 'GET /api/v1/image/external/generate/{id}', 'GET /api/v1/image/external/generate/{id}/image/{index}', 'POST /api/v1/image/external/generate/batch', 'GET /api/v1/image/external/history'],
  },
  {
    section: 'llm',
    sectionTitle: 'LLM',
    sectionIcon: 'brain',
    sectionColor: 'from-blue-500/20 to-cyan-500/10 border-blue-500/30',
    sectionTag: 'vLLM',
    title: 'Overview',
    text: 'Large language models served via vLLM with an OpenAI-compatible API. Stack also provides proxy routes at /api/v1/llm/* that forward to the LLM service, supporting thinking mode (extended reasoning) and fast mode (quick responses). Stack manages model lifecycle: starting, stopping, memory budgeting. Works with OpenAI Python SDK.',
    endpoints: [],
  },
  {
    section: 'llm',
    sectionTitle: 'LLM',
    sectionIcon: 'brain',
    sectionColor: 'from-blue-500/20 to-cyan-500/10 border-blue-500/30',
    sectionTag: 'vLLM',
    title: 'Stack LLM Proxy',
    text: 'Stack proxies LLM requests through /api/v1/llm/* so you do not need to know the vLLM port. Routes: /api/v1/llm/v1/chat/completions (standard), /api/v1/llm/v1/thinking/chat/completions (extended reasoning), /api/v1/llm/v1/fast/chat/completions (quick responses). All support SSE streaming.',
    endpoints: ['POST /api/v1/llm/v1/chat/completions', 'POST /api/v1/llm/v1/thinking/chat/completions', 'POST /api/v1/llm/v1/fast/chat/completions'],
  },
  {
    section: 'llm',
    sectionTitle: 'LLM',
    sectionIcon: 'brain',
    sectionColor: 'from-blue-500/20 to-cyan-500/10 border-blue-500/30',
    sectionTag: 'vLLM',
    title: 'Model Lifecycle',
    text: 'LLM models discovered from /home/swhite/models/llm/ and managed through Stack model API. List models filtered by type=llm. Get details including endpoint URL. Start model to load into GPU via vLLM. Stop model to release VRAM. Restart model.',
    endpoints: ['GET /api/v1/models', 'GET /api/v1/models/{id}', 'POST /api/v1/models/{id}/start', 'POST /api/v1/models/{id}/stop', 'POST /api/v1/models/{id}/restart'],
  },
  {
    section: 'llm',
    sectionTitle: 'LLM',
    sectionIcon: 'brain',
    sectionColor: 'from-blue-500/20 to-cyan-500/10 border-blue-500/30',
    sectionTag: 'vLLM',
    title: 'OpenAI-Compatible API',
    text: 'Once running, vLLM serves OpenAI-compatible API. Use model endpoint as base_url and any model name. Chat completion via /v1/chat/completions with messages, temperature, max_tokens. Text completion via /v1/completions. List available models via /v1/models. Works with OpenAI Python SDK: set base_url to vLLM instance, api_key not-needed.',
    endpoints: ['POST /v1/chat/completions', 'POST /v1/completions', 'GET /v1/models'],
  },
  {
    section: 'llm',
    sectionTitle: 'LLM',
    sectionIcon: 'brain',
    sectionColor: 'from-blue-500/20 to-cyan-500/10 border-blue-500/30',
    sectionTag: 'vLLM',
    title: 'Streaming Responses',
    text: 'vLLM supports streaming for both chat and text completions. Set stream: true. Each chunk is SSE (Server-Sent Events). Python streaming with OpenAI SDK: iterate over stream chunks, access delta content.',
    endpoints: [],
  },
  {
    section: 'llm',
    sectionTitle: 'LLM',
    sectionIcon: 'brain',
    sectionColor: 'from-blue-500/20 to-cyan-500/10 border-blue-500/30',
    sectionTag: 'vLLM',
    title: 'Complete Integration Workflow',
    text: 'Full Python integration: start model via Stack API, wait for ready status, use OpenAI SDK with vLLM endpoint, generate responses, clean up by stopping model. Includes polling loop and error handling.',
    endpoints: [],
  },
  {
    section: 'llm',
    sectionTitle: 'LLM',
    sectionIcon: 'brain',
    sectionColor: 'from-blue-500/20 to-cyan-500/10 border-blue-500/30',
    sectionTag: 'vLLM',
    title: 'Memory Planning',
    text: 'LLMs are memory-intensive. Use evaluate endpoint before starting to avoid OOM errors. Check memory feasibility for a model. If conflict, create a plan to swap models. Execute the plan. Includes feasible flag, required and available memory, conflicts with priority levels.',
    endpoints: ['POST /api/v1/evaluate', 'POST /api/v1/plan', 'POST /api/v1/execute'],
  },
];

function HighlightText({ text, query }: { text: string; query: string }) {
  if (!query) return <>{text}</>;

  const parts: { text: string; match: boolean }[] = [];
  const lowerText = text.toLowerCase();
  const lowerQuery = query.toLowerCase();
  let lastIndex = 0;

  let index = lowerText.indexOf(lowerQuery, lastIndex);
  while (index !== -1) {
    if (index > lastIndex) {
      parts.push({ text: text.slice(lastIndex, index), match: false });
    }
    parts.push({ text: text.slice(index, index + query.length), match: true });
    lastIndex = index + query.length;
    index = lowerText.indexOf(lowerQuery, lastIndex);
  }
  if (lastIndex < text.length) {
    parts.push({ text: text.slice(lastIndex), match: false });
  }

  return (
    <>
      {parts.map((part, i) =>
        part.match ? (
          <mark key={i} className="bg-amber-500/30 text-amber-200 rounded-sm px-0.5">
            {part.text}
          </mark>
        ) : (
          <span key={i}>{part.text}</span>
        ),
      )}
    </>
  );
}

function useDebouncedValue<T>(value: T, delay: number): T {
  const [debounced, setDebounced] = useState(value);

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);

  return debounced;
}

export function HelpHub() {
  const [section, setSection] = useState<Section>('hub');
  const [searchInput, setSearchInput] = useState('');
  const searchQuery = useDebouncedValue(searchInput, 200);
  const inputRef = useRef<HTMLInputElement>(null);

  const goBack = () => setSection('hub');

  const results = useMemo(() => {
    if (!searchQuery.trim()) return [];

    const q = searchQuery.toLowerCase().trim();
    return searchData.filter((entry) => {
      if (entry.title.toLowerCase().includes(q)) return true;
      if (entry.text.toLowerCase().includes(q)) return true;
      if (entry.endpoints.some((ep) => ep.toLowerCase().includes(q))) return true;
      if (entry.sectionTitle.toLowerCase().includes(q)) return true;
      return false;
    });
  }, [searchQuery]);

  const clearSearch = useCallback(() => {
    setSearchInput('');
    inputRef.current?.focus();
  }, []);

  if (section === 'voice') return <HelpVoice onBack={goBack} />;
  if (section === 'music') return <HelpMusic onBack={goBack} />;
  if (section === 'image') return <HelpImage onBack={goBack} />;
  if (section === 'llm') return <HelpLLM onBack={goBack} />;

  const isSearching = searchQuery.trim().length > 0;

  return (
    <div className="mx-auto max-w-4xl space-y-8">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">API Reference</h1>
        <p className="mt-1 text-sm text-gray-400">
          Service documentation and integration guides. Each page contains enough detail for an AI agent or developer to build against these APIs.
        </p>
      </div>

      <div className="relative">
        <svg
          className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-500 pointer-events-none"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2}
        >
          <path strokeLinecap="round" strokeLinejoin="round" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
        </svg>
        <input
          ref={inputRef}
          type="text"
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          placeholder="Search documentation..."
          className="w-full rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 py-2.5 pl-10 pr-10 text-sm text-gray-900 dark:text-gray-100 placeholder-gray-400 dark:placeholder-gray-500 focus:border-blue-500 dark:focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500 transition-colors"
        />
        {searchInput && (
          <button
            onClick={clearSearch}
            className="absolute right-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400 hover:text-gray-200 transition-colors"
          >
            <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        )}
      </div>

      {isSearching ? (
        results.length > 0 ? (
          <div className="space-y-3">
            <p className="text-xs text-gray-500">
              {results.length} result{results.length !== 1 ? 's' : ''} across {new Set(results.map((r) => r.section)).size} section{new Set(results.map((r) => r.section)).size !== 1 ? 's' : ''}
            </p>
            <div className="space-y-2">
              {results.map((entry, i) => (
                <button
                  key={i}
                  onClick={() => setSection(entry.section)}
                  className="w-full text-left rounded-xl border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900/50 p-4 transition-all hover:border-gray-300 dark:hover:border-gray-700 hover:shadow-md hover:shadow-black/10"
                >
                  <div className="flex items-center gap-2 mb-2">
                    <svg
                      className="h-4 w-4 text-gray-500"
                      fill="none"
                      viewBox="0 0 24 24"
                      stroke="currentColor"
                      strokeWidth={1.5}
                    >
                      <path strokeLinecap="round" strokeLinejoin="round" d={iconPaths[entry.sectionIcon]} />
                    </svg>
                    <span className="text-[10px] font-semibold uppercase tracking-widest text-gray-500">
                      {entry.sectionTitle}
                    </span>
                    <span className="rounded-full bg-white/5 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-widest text-gray-600 dark:text-gray-500">
                      {entry.sectionTag}
                    </span>
                  </div>
                  <h3 className="text-sm font-semibold text-gray-900 dark:text-gray-100 mb-1">
                    <HighlightText text={entry.title} query={searchQuery} />
                  </h3>
                  <p className="text-xs text-gray-500 dark:text-gray-400 leading-relaxed line-clamp-3">
                    <HighlightText text={entry.text} query={searchQuery} />
                  </p>
                  {entry.endpoints.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {entry.endpoints.map((ep, j) => {
                        const match = ep.toLowerCase().includes(searchQuery.toLowerCase());
                        return (
                          <code
                            key={j}
                            className={`text-[10px] rounded px-1.5 py-0.5 ${
                              match
                                ? 'bg-amber-500/20 text-amber-300'
                                : 'bg-gray-100 dark:bg-gray-800 text-gray-500 dark:text-gray-400'
                            }`}
                          >
                            <HighlightText text={ep} query={searchQuery} />
                          </code>
                        );
                      })}
                    </div>
                  )}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="flex flex-col items-center justify-center py-16 text-center">
            <svg
              className="h-12 w-12 text-gray-600 mb-4"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={1}
            >
              <path strokeLinecap="round" strokeLinejoin="round" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
            </svg>
            <p className="text-sm font-medium text-gray-400">No results found</p>
            <p className="mt-1 text-xs text-gray-600">
              No documentation matching &ldquo;{searchQuery}&rdquo;
            </p>
            <button
              onClick={clearSearch}
              className="mt-4 text-xs text-blue-400 hover:text-blue-300 transition-colors"
            >
              Clear search
            </button>
          </div>
        )
      ) : (
        <>
          <div className="grid grid-cols-2 gap-4">
            {sections.map((s) => (
              <button
                key={s.key}
                onClick={() => setSection(s.key)}
                className={`group relative overflow-hidden rounded-xl border bg-gradient-to-br p-6 text-left transition-all hover:scale-[1.02] hover:shadow-lg hover:shadow-black/20 ${s.color}`}
              >
                <div className="flex items-start justify-between">
                  <svg
                    className="h-6 w-6 text-gray-400 transition-colors group-hover:text-gray-200"
                    fill="none"
                    viewBox="0 0 24 24"
                    stroke="currentColor"
                    strokeWidth={1.5}
                  >
                    <path strokeLinecap="round" strokeLinejoin="round" d={iconPaths[s.icon]} />
                  </svg>
                  <span className="rounded-full bg-white/5 px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-widest text-gray-500">
                    {s.tag}
                  </span>
                </div>
                <h2 className="mt-4 text-lg font-semibold">{s.title}</h2>
                <p className="mt-1.5 text-sm leading-relaxed text-gray-400">{s.desc}</p>
                <div className="mt-4 text-xs font-medium text-gray-500 transition-colors group-hover:text-gray-300">
                  View reference &rarr;
                </div>
              </button>
            ))}
          </div>

          <div className="rounded-lg border border-gray-200 dark:border-gray-800 bg-gray-50 dark:bg-gray-900/50 p-4">
            <h3 className="text-xs font-medium uppercase tracking-wider text-gray-500">Base URL</h3>
            <code className="mt-1 block text-sm text-blue-400">http://localhost:8080</code>
            <p className="mt-2 text-xs text-gray-500">
              All endpoints below are prefixed with <code className="text-gray-400">/api/v1</code>. Authentication uses a Bearer token for external endpoints.
            </p>
          </div>
        </>
      )}
    </div>
  );
}
