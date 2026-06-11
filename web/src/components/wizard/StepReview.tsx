import { useState, useEffect, useRef } from 'react';
import type { ImageConfig, ImageGeneration } from '../../types';
import { api } from '../../api';
import { useToast } from '../Toast';

interface Props {
  config: ImageConfig;
  onGenerate: (config: ImageConfig) => Promise<{ id: string } | null>;
  onSchedule: (config: ImageConfig, scheduledFor: string) => Promise<void>;
  onJumpToStep: (step: number) => void;
}

export function StepReview({ config, onGenerate, onSchedule, onJumpToStep }: Props) {
  const [generating, setGenerating] = useState(false);
  const [generation, setGeneration] = useState<ImageGeneration | null>(null);
  const [generationId, setGenerationId] = useState<string | null>(null);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [showSchedule, setShowSchedule] = useState(false);
  const [scheduledFor, setScheduledFor] = useState('');
  const [previewImage, setPreviewImage] = useState<string | null>(null);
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
        } else if (gen.status === 'failed') {
          setGenerating(false);
          clearInterval(pollRef.current);
          addToast('Image generation failed', 'error');
        }
      } catch {
        // Continue polling
      }
    }, 2000);
    return () => clearInterval(pollRef.current);
  }, [generationId, generating]);

  async function handleGenerate() {
    setGenerating(true);
    setGeneration(null);
    try {
      const result = await onGenerate(config);
      if (result?.id) setGenerationId(result.id);
    } catch {
      setGenerating(false);
    }
  }

  async function handleSchedule() {
    if (!scheduledFor) return;
    try {
      await onSchedule(config, new Date(scheduledFor).toISOString());
      setShowSchedule(false);
      setScheduledFor('');
    } catch { /* onSchedule handles toast */ }
  }

  const loraLabel = config.lora_name || 'Base model';
  const dimLabel = `${config.width}×${config.height}`;
  const qualityLabel = config.num_inference_steps <= 4 ? 'Draft' : config.num_inference_steps <= 8 ? 'Standard' : config.num_inference_steps <= 12 ? 'High' : 'Ultra';

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <div className="text-center space-y-1">
        <h2 className="text-lg font-semibold text-gray-800 dark:text-gray-200">Review & Generate</h2>
        <p className="text-xs text-gray-500 dark:text-gray-400">Review your settings and generate your image.</p>
      </div>

      {/* Config summary */}
      <div className="rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 divide-y divide-gray-100 dark:divide-gray-700">
        <SummaryRow label="Prompt" value={config.prompt || '(empty)'} onEdit={() => onJumpToStep(1)} />
        <SummaryRow label="Style" value={loraLabel} onEdit={() => onJumpToStep(2)} />
        <SummaryRow label="Composition" value={`${dimLabel} · ${qualityLabel} · ${config.num_images} image${config.num_images > 1 ? 's' : ''}`} onEdit={() => onJumpToStep(3)} />
        {config.negative_prompt && <SummaryRow label="Negative" value={config.negative_prompt} onEdit={() => onJumpToStep(1)} />}
      </div>

      {/* Advanced params */}
      <button
        onClick={() => setShowAdvanced(!showAdvanced)}
        className="text-xs text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300 transition-colors"
      >
        {showAdvanced ? 'Hide' : 'Show'} advanced settings...
      </button>
      {showAdvanced && (
        <div className="grid grid-cols-3 gap-2 rounded border border-gray-200 dark:border-gray-700 p-3 text-xs">
          <div>
            <span className="text-gray-400 dark:text-gray-500">Seed</span>
            <p className="text-gray-700 dark:text-gray-300">{config.seed ?? 'Random'}</p>
          </div>
          <div>
            <span className="text-gray-400 dark:text-gray-500">Format</span>
            <p className="text-gray-700 dark:text-gray-300">{config.output_format.toUpperCase()}</p>
          </div>
          <div>
            <span className="text-gray-400 dark:text-gray-500">Scheduler</span>
            <p className="text-gray-700 dark:text-gray-300">{config.scheduler || 'Default'}</p>
          </div>
        </div>
      )}

      {/* Generate buttons */}
      <div className="flex items-center gap-3">
        <button
          onClick={handleGenerate}
          disabled={generating || !config.prompt.trim()}
          className="rounded-lg bg-pink-600 px-6 py-2.5 text-sm font-medium text-white hover:bg-pink-500 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
        >
          {generating ? (
            <span className="flex items-center gap-2">
              <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-white border-t-transparent" />
              Generating...
            </span>
          ) : (
            `Generate${config.num_images > 1 ? ` ${config.num_images} Images` : ''}`
          )}
        </button>

        {/* Schedule */}
        <div className="relative">
          <button
            onClick={() => setShowSchedule(!showSchedule)}
            disabled={generating}
            className="rounded-lg border border-gray-200 dark:border-gray-700 px-3 py-2 text-xs text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors"
            title="Schedule for later"
          >
            🕐 Schedule
          </button>
          {showSchedule && (
            <div className="absolute left-0 top-full mt-1 z-10 rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-3 shadow-lg w-56">
              <label className="text-xs text-gray-500 dark:text-gray-400 block mb-1">Schedule for:</label>
              <input
                type="datetime-local"
                value={scheduledFor}
                onChange={(e) => setScheduledFor(e.target.value)}
                className="w-full rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 px-2 py-1 text-xs text-gray-900 dark:text-gray-300 focus:border-pink-500 focus:outline-none"
              />
              <button
                onClick={handleSchedule}
                disabled={!scheduledFor}
                className="mt-2 w-full rounded bg-pink-600 px-2 py-1 text-xs text-white hover:bg-pink-500 disabled:opacity-50"
              >
                Schedule
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Generated images */}
      {generation?.status === 'completed' && generation.image_paths.length > 0 && (
        <div className="space-y-2 pt-2 border-t border-gray-200 dark:border-gray-700">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-medium text-gray-500 dark:text-gray-400">Generated Images</h4>
            <span className="text-[10px] text-gray-400 dark:text-gray-500">
              {generation.generation_time_seconds.toFixed(1)}s
            </span>
          </div>
          <div className={`grid gap-2 ${generation.image_paths.length === 1 ? 'grid-cols-1' : 'grid-cols-2'}`}>
            {generation.image_paths.map((_, index) => (
              <div
                key={index}
                className="relative group cursor-pointer rounded-lg overflow-hidden border border-gray-200 dark:border-gray-700 bg-gray-100 dark:bg-gray-800"
                onClick={() => setPreviewImage(api.getImageFileUrl(generation.id, index))}
              >
                <img
                  src={api.getImageThumbnailUrl(generation.id, index)}
                  alt={`Generated ${index + 1}`}
                  className="w-full h-auto"
                  loading="lazy"
                />
                <div className="absolute inset-0 bg-black/0 group-hover:bg-black/20 transition-colors flex items-center justify-center">
                  <span className="opacity-0 group-hover:opacity-100 transition-opacity text-white text-xs font-medium">
                    View full size
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Full-size preview modal */}
      {previewImage && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4"
          onClick={() => setPreviewImage(null)}
        >
          <div className="relative max-w-4xl max-h-[90vh]" onClick={(e) => e.stopPropagation()}>
            <img src={previewImage} alt="Full size" className="max-w-full max-h-[90vh] object-contain rounded-lg" />
            <button
              onClick={() => setPreviewImage(null)}
              className="absolute top-2 right-2 rounded-full bg-black/60 p-1.5 text-white hover:bg-black/80"
            >
              <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
            <a
              href={previewImage}
              download
              className="absolute bottom-2 right-2 rounded bg-black/60 px-3 py-1.5 text-xs text-white hover:bg-black/80"
            >
              Download
            </a>
          </div>
        </div>
      )}
    </div>
  );
}

function SummaryRow({ label, value, onEdit }: { label: string; value: string; onEdit: () => void }) {
  return (
    <div className="flex items-center justify-between px-3 py-2">
      <div className="min-w-0 flex-1">
        <span className="text-[10px] text-gray-400 dark:text-gray-500 uppercase tracking-wide">{label}</span>
        <p className="text-xs text-gray-700 dark:text-gray-300 truncate">{value}</p>
      </div>
      <button onClick={onEdit} className="ml-2 text-[10px] text-pink-500 hover:text-pink-400 whitespace-nowrap">
        Edit
      </button>
    </div>
  );
}
