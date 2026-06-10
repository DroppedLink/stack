import { useState, useEffect, useRef } from 'react';
import { api } from '../api';
import { useToast } from '../components/Toast';
import { ImageConfigCard } from '../components/ImageConfigCard';
import { ImageGallery } from '../components/ImageGallery';
import type { ImageConfig, ImageGeneration, ImagePreset } from '../types';

type Tab = 'generate' | 'gallery' | 'presets';

interface Props {
  imageModelRunning: boolean;
  imageModelId: string;
  onStart: (id: string) => void;
}

export function ImageStudio({ imageModelRunning, imageModelId, onStart }: Props) {
  const [tab, setTab] = useState<Tab>('generate');
  const [starting, setStarting] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [generationId, setGenerationId] = useState<string | null>(null);
  const [generation, setGeneration] = useState<ImageGeneration | null>(null);
  const [galleryRefresh, setGalleryRefresh] = useState(0);
  const [initialConfig, setInitialConfig] = useState<ImageConfig | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval>>();
  const { addToast } = useToast();

  // Poll generation status
  useEffect(() => {
    if (!generationId || !generating) return;

    pollRef.current = setInterval(async () => {
      try {
        const gen = await api.getImageGeneration(generationId);
        setGeneration(gen);
        if (gen.status === 'completed') {
          setGenerating(false);
          clearInterval(pollRef.current);
          setGalleryRefresh((n) => n + 1);
        } else if (gen.status === 'failed') {
          setGenerating(false);
          clearInterval(pollRef.current);
          addToast('Image generation failed', 'error');
        }
      } catch {
        // Continue polling on transient errors
      }
    }, 2000);

    return () => clearInterval(pollRef.current);
  }, [generationId, generating]);

  async function handleStart() {
    setStarting(true);
    try {
      if (imageModelId) {
        onStart(imageModelId);
      } else {
        // Fallback: find any available image model
        const models = await api.listModels();
        const img = models.find((m) => m.type === 'image_gen');
        if (img) {
          onStart(img.id);
        } else {
          addToast('No image model found', 'error');
        }
      }
    } catch (e: any) {
      addToast(e?.detail?.message || 'Failed to start image model', 'error');
    }
    setStarting(false);
  }

  async function handleBatchGenerate(configs: ImageConfig[]) {
    setGenerating(true);
    setGeneration(null);
    setGenerationId(null);
    try {
      const result = await api.generateImageBatch(configs);
      if (result.generations.length > 0) {
        // Track the first generation for display; poll all
        setGenerationId(result.generations[0].id);
        addToast(`Batch: ${result.generations.length} images queued`, 'info');
      }
    } catch (e: any) {
      setGenerating(false);
      addToast(e?.detail || 'Failed to start batch generation', 'error');
    }
  }

  async function handleSchedule(config: ImageConfig, scheduledFor: string) {
    try {
      const result = await api.scheduleImageGeneration(config, scheduledFor);
      addToast(`Scheduled for ${new Date(result.scheduled_for).toLocaleString()}`, 'success');
    } catch (e: any) {
      addToast(e?.detail || 'Failed to schedule generation', 'error');
    }
  }

  async function handleGenerate(config: ImageConfig) {
    setGenerating(true);
    setGeneration(null);
    setGenerationId(null);
    try {
      const resp = await api.generateImage(config);
      setGenerationId(resp.id);
      if (resp.auto_started) {
        addToast(`Auto-started ${resp.auto_started}`, 'info');
      }
    } catch (e: any) {
      setGenerating(false);
      addToast(e?.detail || 'Failed to start generation', 'error');
    }
  }

  function handleLoadConfig(config: ImageConfig) {
    setInitialConfig(config);
    setTab('generate');
  }

  if (!imageModelRunning) {
    return (
      <div className="flex flex-col items-center justify-center gap-6 py-20">
        <div className="text-6xl">🎨</div>
        <h2 className="text-xl font-semibold">Image Generation</h2>
        <p className="max-w-md text-center text-sm text-gray-400">
          Generate images from text prompts with LoRA style support, batch and scheduled generation.
          Start an image model to begin.
        </p>
        <button
          onClick={handleStart}
          disabled={starting}
          className="rounded-lg bg-pink-600 px-6 py-2.5 text-sm font-medium text-white transition-colors hover:bg-pink-500 disabled:opacity-50"
        >
          {starting ? 'Starting...' : imageModelId ? 'Start Image Model' : 'Find Image Model'}
        </button>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-gray-200 dark:border-gray-800 px-4 py-2">
        <div className="flex items-center gap-3">
          <div className="flex rounded-lg border border-gray-200 dark:border-gray-800 overflow-hidden">
            <button
              onClick={() => setTab('generate')}
              className={`px-3 py-1 text-xs transition-colors ${tab === 'generate' ? 'bg-gray-100 dark:bg-gray-800 text-pink-700 dark:text-pink-300' : 'text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200'}`}
            >
              Generate
            </button>
            <button
              onClick={() => setTab('gallery')}
              className={`px-3 py-1 text-xs transition-colors ${tab === 'gallery' ? 'bg-gray-100 dark:bg-gray-800 text-pink-700 dark:text-pink-300' : 'text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200'}`}
            >
              Gallery
            </button>
            <button
              onClick={() => setTab('presets')}
              className={`px-3 py-1 text-xs transition-colors ${tab === 'presets' ? 'bg-gray-100 dark:bg-gray-800 text-pink-700 dark:text-pink-300' : 'text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200'}`}
            >
              Presets
            </button>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className="inline-block h-2 w-2 rounded-full bg-emerald-500" />
          <span className="text-xs text-gray-500 dark:text-gray-400">Image model running</span>
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto">
        {tab === 'generate' ? (
          <div className="mx-auto max-w-2xl p-4">
            <ImageConfigCard
              generating={generating}
              generation={generation}
              onGenerate={handleGenerate}
              onBatchGenerate={handleBatchGenerate}
              onSchedule={handleSchedule}
              initialConfig={initialConfig}
              onConfigConsumed={() => setInitialConfig(null)}
            />
          </div>
        ) : tab === 'gallery' ? (
          <ImageGallery refreshTrigger={galleryRefresh} />
        ) : (
          <ImagePresetsTab onLoadConfig={handleLoadConfig} />
        )}
      </div>
    </div>
  );
}

function ImagePresetsTab({ onLoadConfig }: { onLoadConfig: (config: ImageConfig) => void }) {
  const [presets, setPresets] = useState<ImagePreset[]>([]);
  const [loading, setLoading] = useState(true);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState('');
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const { addToast } = useToast();

  useEffect(() => {
    loadPresets();
  }, []);

  async function loadPresets() {
    try {
      const list = await api.listImagePresets();
      setPresets(list);
    } catch { /* ignore */ }
    setLoading(false);
  }

  async function renamePreset(id: string) {
    if (!editName.trim()) { setEditingId(null); return; }
    try {
      await api.updateImagePreset(id, { name: editName.trim() });
      setEditingId(null);
      loadPresets();
    } catch (e: any) {
      addToast(e?.detail || 'Failed to rename preset', 'error');
    }
  }

  async function deletePreset(id: string) {
    try {
      await api.deleteImagePreset(id);
      setConfirmDelete(null);
      loadPresets();
    } catch (e: any) {
      addToast(e?.detail || 'Failed to delete preset', 'error');
    }
  }

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center">
        <span className="text-xs text-gray-400 dark:text-gray-600">Loading...</span>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-2xl p-4 space-y-3">
      <h3 className="text-sm font-medium text-gray-700 dark:text-gray-300">Image Presets ({presets.length})</h3>

      {presets.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-12 text-gray-400 dark:text-gray-600 text-sm">
          <p>No presets saved yet.</p>
          <p className="text-xs mt-1">Generate an image, then save the config as a preset from the Generate tab.</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {presets.map((preset) => (
            <div
              key={preset.id}
              className="group relative rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-3 hover:border-gray-300 dark:hover:border-gray-700 transition-colors"
            >
              {editingId === preset.id ? (
                <form onSubmit={(e) => { e.preventDefault(); renamePreset(preset.id); }} className="flex items-center gap-1">
                  <input
                    type="text"
                    value={editName}
                    onChange={(e) => setEditName(e.target.value)}
                    autoFocus
                    onKeyDown={(e) => { if (e.key === 'Escape') setEditingId(null); }}
                    className="rounded border border-violet-400 dark:border-violet-600 bg-white dark:bg-gray-800 px-2 py-1 text-xs text-gray-900 dark:text-gray-300 w-full focus:outline-none"
                  />
                  <button type="submit" className="text-xs text-violet-500 hover:text-violet-400">OK</button>
                  <button type="button" onClick={() => setEditingId(null)} className="text-xs text-gray-400 hover:text-gray-300">X</button>
                </form>
              ) : confirmDelete === preset.id ? (
                <div className="flex items-center gap-2">
                  <span className="text-xs text-red-500">Delete {preset.name}?</span>
                  <button onClick={() => deletePreset(preset.id)} className="text-xs text-red-500 hover:text-red-400 font-medium">Yes</button>
                  <button onClick={() => setConfirmDelete(null)} className="text-xs text-gray-400 hover:text-gray-300">No</button>
                </div>
              ) : (
                <>
                  <div className="text-xs font-medium text-gray-800 dark:text-gray-200">{preset.name}</div>
                  <div className="text-[10px] text-gray-400 dark:text-gray-500 mt-0.5">
                    {preset.config.width}x{preset.config.height} &middot; {preset.config.num_inference_steps} steps &middot; {preset.config.output_format.toUpperCase()}
                    {preset.config.lora_name ? ` · ${preset.config.lora_name}` : ''}
                  </div>
                  <p className="text-[10px] text-gray-400 dark:text-gray-500 mt-1 line-clamp-1">{preset.config.prompt || 'No prompt'}</p>
                  <div className="absolute top-1.5 right-1.5 hidden group-hover:flex gap-0.5">
                    <button
                      onClick={() => onLoadConfig(preset.config)}
                      className="rounded bg-gray-100 dark:bg-gray-700 px-1.5 py-0.5 text-[9px] text-gray-500 dark:text-gray-400 hover:text-violet-600 dark:hover:text-violet-400 hover:bg-violet-50 dark:hover:bg-violet-900/30"
                    >
                      Load
                    </button>
                    <button
                      onClick={() => { setEditingId(preset.id); setEditName(preset.name); }}
                      className="rounded bg-gray-100 dark:bg-gray-700 px-1.5 py-0.5 text-[9px] text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200"
                    >
                      Edit
                    </button>
                    <button
                      onClick={() => setConfirmDelete(preset.id)}
                      className="rounded bg-gray-100 dark:bg-gray-700 px-1.5 py-0.5 text-[9px] text-gray-400 dark:text-gray-500 hover:text-red-500 dark:hover:text-red-400"
                    >
                      Del
                    </button>
                  </div>
                </>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
