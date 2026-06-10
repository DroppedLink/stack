import { useState, useEffect, useRef } from 'react';
import { api } from '../api';
import { useToast } from '../components/Toast';
import { ImageConfigCard } from '../components/ImageConfigCard';
import { ImageGallery } from '../components/ImageGallery';
import type { ImageConfig, ImageGeneration } from '../types';

type Tab = 'generate' | 'gallery';

interface Props {
  fluxDevRunning: boolean;
}

export function ImageStudio({ fluxDevRunning }: Props) {
  const [tab, setTab] = useState<Tab>('generate');
  const [starting, setStarting] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [generationId, setGenerationId] = useState<string | null>(null);
  const [generation, setGeneration] = useState<ImageGeneration | null>(null);
  const [galleryRefresh, setGalleryRefresh] = useState(0);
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
      await api.startModel('flux-dev');
    } catch (e: any) {
      addToast(e?.detail?.message || 'Failed to start Flux Dev', 'error');
    }
    setStarting(false);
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

  if (!fluxDevRunning) {
    return (
      <div className="flex flex-col items-center justify-center gap-6 py-20">
        <div className="text-6xl">🎨</div>
        <h2 className="text-xl font-semibold">Image Generation</h2>
        <p className="max-w-md text-center text-sm text-gray-400">
          Generate images from text prompts using Flux Dev (FP8). Supports LoRA style models, multiple output formats, and batch generation.
          Requires ~16GB VRAM.
        </p>
        <button
          onClick={handleStart}
          disabled={starting}
          className="rounded-lg bg-pink-600 px-6 py-2.5 text-sm font-medium text-white transition-colors hover:bg-pink-500 disabled:opacity-50"
        >
          {starting ? 'Starting...' : 'Start Flux Dev'}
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
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className="inline-block h-2 w-2 rounded-full bg-emerald-500" />
          <span className="text-xs text-gray-500 dark:text-gray-400">Flux Dev running</span>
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
            />
          </div>
        ) : (
          <ImageGallery refreshTrigger={galleryRefresh} />
        )}
      </div>
    </div>
  );
}
