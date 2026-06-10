import { useState, useEffect } from 'react';
import type { ImageConfig, ImageGeneration, LoRAModel } from '../types';
import { api } from '../api';
import { useToast } from './Toast';

interface Props {
  generating: boolean;
  generation: ImageGeneration | null;
  onGenerate: (config: ImageConfig) => void;
  onBatchGenerate?: (configs: ImageConfig[]) => void;
  onSchedule?: (config: ImageConfig, scheduledFor: string) => void;
  initialConfig?: ImageConfig | null;
  onConfigConsumed?: () => void;
}

const DIMENSION_PRESETS = [
  { label: '1024 x 1024', width: 1024, height: 1024 },
  { label: '1024 x 768', width: 1024, height: 768 },
  { label: '768 x 1024', width: 768, height: 1024 },
  { label: '768 x 768', width: 768, height: 768 },
];

const DEFAULT_CONFIG: ImageConfig = {
  prompt: '',
  negative_prompt: '',
  width: 1024,
  height: 1024,
  num_inference_steps: 28,
  guidance_scale: 3.5,
  seed: null,
  num_images: 1,
  lora_name: '',
  lora_strength: 1.0,
  output_format: 'png',
  scheduler: '',
};

export function ImageConfigCard({ generating, generation, onGenerate, onBatchGenerate, onSchedule, initialConfig, onConfigConsumed }: Props) {
  const [config, setConfig] = useState<ImageConfig>({ ...DEFAULT_CONFIG });
  const [loras, setLoras] = useState<LoRAModel[]>([]);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [showNegative, setShowNegative] = useState(false);
  const [previewImage, setPreviewImage] = useState<string | null>(null);
  const [batchMode, setBatchMode] = useState(false);
  const [batchPrompts, setBatchPrompts] = useState<string[]>([]);
  const [showSchedule, setShowSchedule] = useState(false);
  const [scheduledFor, setScheduledFor] = useState('');
  const { addToast } = useToast();

  useEffect(() => {
    api.listImageLoras().then(setLoras).catch(() => {});
  }, []);

  // Load config from preset selection
  useEffect(() => {
    if (initialConfig) {
      setConfig(initialConfig);
      onConfigConsumed?.();
    }
  }, [initialConfig]);

  // Reset config when generation completes
  useEffect(() => {
    if (generation?.status === 'completed' && generation.config) {
      // Keep the prompt for convenience, just reset seed
    }
  }, [generation?.status]);

  function handleGenerate() {
    if (!config.prompt.trim()) {
      addToast('Please enter a prompt', 'error');
      return;
    }
    onGenerate(config);
  }

  const inputCls = 'w-full rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-2 py-1 text-xs text-gray-900 dark:text-gray-300 focus:border-violet-500 dark:focus:border-violet-500 focus:outline-none';

  return (
    <div className="rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4 space-y-3">
      {/* Prompt */}
      <div className="space-y-1">
        <label className="text-xs font-medium text-gray-500 dark:text-gray-400">Prompt</label>
        <textarea
          value={config.prompt}
          onChange={(e) => setConfig({ ...config, prompt: e.target.value })}
          placeholder="A majestic mountain landscape at sunset, oil painting style..."
          rows={3}
          className={inputCls}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
              e.preventDefault();
              handleGenerate();
            }
          }}
        />
      </div>

      {/* Negative prompt (collapsible) */}
      <div>
        <button
          onClick={() => setShowNegative(!showNegative)}
          className="text-xs text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300"
        >
          {showNegative ? 'Hide' : 'Show'} negative prompt...
        </button>
        {showNegative && (
          <textarea
            value={config.negative_prompt}
            onChange={(e) => setConfig({ ...config, negative_prompt: e.target.value })}
            placeholder="blurry, low quality, distorted..."
            rows={2}
            className={`${inputCls} mt-1`}
          />
        )}
      </div>

      {/* Dimension presets */}
      <div className="space-y-1">
        <label className="text-xs font-medium text-gray-500 dark:text-gray-400">Dimensions</label>
        <div className="flex flex-wrap gap-1.5">
          {DIMENSION_PRESETS.map((preset) => (
            <button
              key={preset.label}
              onClick={() => setConfig({ ...config, width: preset.width, height: preset.height })}
              className={`rounded px-2 py-1 text-xs transition-colors ${
                config.width === preset.width && config.height === preset.height
                  ? 'bg-violet-100 dark:bg-violet-900/40 text-violet-700 dark:text-violet-300 border border-violet-300 dark:border-violet-700'
                  : 'bg-gray-100 dark:bg-gray-800 text-gray-600 dark:text-gray-400 border border-gray-200 dark:border-gray-700 hover:border-gray-300 dark:hover:border-gray-600'
              }`}
            >
              {preset.label}
            </button>
          ))}
        </div>
        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="text-[10px] text-gray-400 dark:text-gray-500">Width</label>
            <input
              type="number"
              value={config.width}
              onChange={(e) => setConfig({ ...config, width: Math.max(64, Math.round(parseInt(e.target.value) || 1024) / 64) * 64 })}
              className={inputCls}
              step={64}
              min={64}
            />
          </div>
          <div>
            <label className="text-[10px] text-gray-400 dark:text-gray-500">Height</label>
            <input
              type="number"
              value={config.height}
              onChange={(e) => setConfig({ ...config, height: Math.max(64, Math.round(parseInt(e.target.value) || 1024) / 64) * 64 })}
              className={inputCls}
              step={64}
              min={64}
            />
          </div>
        </div>
      </div>

      {/* Sliders row */}
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1">
          <label className="text-xs text-gray-500 dark:text-gray-400">Steps: {config.num_inference_steps}</label>
          <input
            type="range"
            min={1}
            max={100}
            value={config.num_inference_steps}
            onChange={(e) => setConfig({ ...config, num_inference_steps: parseInt(e.target.value) })}
            className="w-full accent-violet-500"
          />
        </div>
        <div className="space-y-1">
          <label className="text-xs text-gray-500 dark:text-gray-400">Guidance: {config.guidance_scale.toFixed(1)}</label>
          <input
            type="range"
            min={0}
            max={50}
            step={0.5}
            value={config.guidance_scale}
            onChange={(e) => setConfig({ ...config, guidance_scale: parseFloat(e.target.value) })}
            className="w-full accent-violet-500"
          />
        </div>
      </div>

      {/* Number of images */}
      <div className="grid grid-cols-3 gap-2">
        <div className="space-y-1">
          <label className="text-xs text-gray-500 dark:text-gray-400">Images</label>
          <select
            value={config.num_images}
            onChange={(e) => setConfig({ ...config, num_images: parseInt(e.target.value) })}
            className={inputCls}
          >
            {[1, 2, 3, 4].map((n) => (
              <option key={n} value={n}>{n}</option>
            ))}
          </select>
        </div>
        <div className="space-y-1">
          <label className="text-xs text-gray-500 dark:text-gray-400">Format</label>
          <select
            value={config.output_format}
            onChange={(e) => setConfig({ ...config, output_format: e.target.value as ImageConfig['output_format'] })}
            className={inputCls}
          >
            <option value="png">PNG</option>
            <option value="jpeg">JPEG</option>
            <option value="webp">WebP</option>
          </select>
        </div>
        <div className="space-y-1">
          <label className="text-xs text-gray-500 dark:text-gray-400">Seed</label>
          <input
            type="number"
            placeholder="Random"
            value={config.seed ?? ''}
            onChange={(e) => {
              const val = e.target.value;
              setConfig({ ...config, seed: val === '' ? null : parseInt(val) || 0 });
            }}
            className={inputCls}
          />
        </div>
      </div>

      {/* LoRA */}
      <div className="space-y-1">
        <label className="text-xs text-gray-500 dark:text-gray-400">LoRA Style</label>
        <div className="grid grid-cols-3 gap-2">
          <div className="col-span-2">
            <select
              value={config.lora_name}
              onChange={(e) => setConfig({ ...config, lora_name: e.target.value })}
              className={inputCls}
            >
              <option value="">None (base model)</option>
              {loras.map((l) => (
                <option key={l.name} value={l.name}>{l.display_name}</option>
              ))}
            </select>
          </div>
          <input
            type="number"
            placeholder="Strength"
            value={config.lora_strength}
            onChange={(e) => setConfig({ ...config, lora_strength: parseFloat(e.target.value) || 1.0 })}
            step={0.1}
            min={0}
            max={1}
            className={inputCls}
            disabled={!config.lora_name}
          />
        </div>
        {config.lora_name && (() => {
          const selectedLora = loras.find((l) => l.name === config.lora_name);
          return selectedLora?.trigger_words ? (
            <p className="text-[10px] text-gray-400 dark:text-gray-500 mt-0.5">
              Trigger words: {selectedLora.trigger_words}
            </p>
          ) : null;
        })()}
      </div>

      {/* Advanced toggle */}
      <button
        onClick={() => setShowAdvanced(!showAdvanced)}
        className="text-xs text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-400"
      >
        {showAdvanced ? 'Hide' : 'Show'} advanced...
      </button>

      {showAdvanced && (
        <div className="space-y-2 rounded border border-gray-200 dark:border-gray-700 p-2">
          <div className="grid grid-cols-2 gap-2">
            <div className="space-y-1">
              <label className="text-xs text-gray-500 dark:text-gray-400">Scheduler</label>
              <select
                value={config.scheduler}
                onChange={(e) => setConfig({ ...config, scheduler: e.target.value })}
                className={inputCls}
              >
                <option value="">Default</option>
                <option value="euler">Euler</option>
                <option value="euler_a">Euler Ancestral</option>
                <option value="dpm++_2m">DPM++ 2M</option>
                <option value="dpm++_2m_karras">DPM++ 2M Karras</option>
                <option value="unipc">UniPC</option>
              </select>
            </div>
          </div>
        </div>
      )}

      {/* Batch mode toggle */}
      {onBatchGenerate && (
        <div className="space-y-2">
          <label className="flex items-center gap-2 text-xs text-gray-500 dark:text-gray-400 cursor-pointer">
            <input
              type="checkbox"
              checked={batchMode}
              onChange={(e) => { setBatchMode(e.target.checked); if (!e.target.checked) setBatchPrompts([]); }}
              className="accent-violet-500"
            />
            Batch mode — generate multiple prompts with same settings
          </label>
          {batchMode && (
            <div className="space-y-1.5 rounded border border-gray-200 dark:border-gray-700 p-2">
              {batchPrompts.map((prompt, idx) => (
                <div key={idx} className="flex items-center gap-1.5">
                  <span className="text-[10px] text-gray-400 w-4">{idx + 2}.</span>
                  <input
                    type="text"
                    value={prompt}
                    onChange={(e) => setBatchPrompts(batchPrompts.map((p, i) => i === idx ? e.target.value : p))}
                    placeholder={`Additional prompt ${idx + 1}...`}
                    className={inputCls}
                  />
                  <button onClick={() => setBatchPrompts(batchPrompts.filter((_, i) => i !== idx))} className="text-gray-400 hover:text-red-500 text-xs">✕</button>
                </div>
              ))}
              <button
                onClick={() => setBatchPrompts([...batchPrompts, ''])}
                disabled={batchPrompts.length >= 9}
                className="text-[10px] text-violet-500 hover:text-violet-400 disabled:opacity-30"
              >
                + Add prompt ({batchPrompts.length + 1}/10 total)
              </button>
            </div>
          )}
        </div>
      )}

      {/* Generate button */}
      <div className="flex items-center gap-2 pt-1">
        {batchMode && onBatchGenerate ? (
          <button
            onClick={() => {
              const allPrompts = [config.prompt, ...batchPrompts].filter(p => p.trim());
              const configs = allPrompts.map(prompt => ({ ...config, prompt }));
              onBatchGenerate(configs);
            }}
            disabled={generating || !config.prompt.trim()}
            className="rounded-lg bg-violet-600 px-4 py-2 text-sm font-medium text-white hover:bg-violet-500 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {generating ? (
              <span className="flex items-center gap-2">
                <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-white border-t-transparent" />
                Generating...
              </span>
            ) : (
              `Generate ${1 + batchPrompts.filter(p => p.trim()).length} Images`
            )}
          </button>
        ) : (
          <button
            onClick={handleGenerate}
            disabled={generating || !config.prompt.trim()}
            className="rounded-lg bg-violet-600 px-4 py-2 text-sm font-medium text-white hover:bg-violet-500 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {generating ? (
              <span className="flex items-center gap-2">
                <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-white border-t-transparent" />
                Generating...
              </span>
            ) : (
              'Generate'
            )}
          </button>
        )}
        <span className="text-[10px] text-gray-400 dark:text-gray-500">
          {config.width}x{config.height} &middot; {config.num_inference_steps} steps &middot; {config.num_images} image{config.num_images > 1 ? 's' : ''}
        </span>
        {/* Schedule button */}
        {onSchedule && !batchMode && (
          <div className="relative">
            <button
              onClick={() => setShowSchedule(!showSchedule)}
              className="rounded-lg border border-gray-200 dark:border-gray-700 px-2 py-1.5 text-xs text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors"
              title="Schedule for later"
            >
              🕐
            </button>
            {showSchedule && (
              <div className="absolute left-0 top-full mt-1 z-10 rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-3 shadow-lg w-56">
                <label className="text-xs text-gray-500 dark:text-gray-400 block mb-1.5">Schedule generation for:</label>
                <input
                  type="datetime-local"
                  value={scheduledFor}
                  onChange={(e) => setScheduledFor(e.target.value)}
                  className="w-full rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 px-2 py-1.5 text-xs text-gray-900 dark:text-gray-300 focus:border-violet-500 focus:outline-none"
                />
                <button
                  onClick={() => {
                    if (scheduledFor) {
                      onSchedule(config, new Date(scheduledFor).toISOString());
                      setShowSchedule(false);
                      setScheduledFor('');
                    }
                  }}
                  disabled={!scheduledFor}
                  className="mt-2 w-full rounded bg-violet-600 px-2 py-1.5 text-xs text-white hover:bg-violet-500 disabled:opacity-50 transition-colors"
                >
                  Schedule
                </button>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Generated images grid */}
      {generation?.status === 'completed' && generation.image_paths.length > 0 && (
        <div className="space-y-2 pt-2 border-t border-gray-200 dark:border-gray-700">
          <h4 className="text-xs font-medium text-gray-500 dark:text-gray-400">Generated Images</h4>
          <div className={`grid gap-2 ${generation.image_paths.length === 1 ? 'grid-cols-1' : generation.image_paths.length === 2 ? 'grid-cols-2' : 'grid-cols-2'}`}>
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
          <p className="text-[10px] text-gray-400 dark:text-gray-500">
            Generated in {generation.generation_time_seconds.toFixed(1)}s
          </p>
        </div>
      )}

      {/* Full-size preview modal */}
      {previewImage && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4"
          onClick={() => setPreviewImage(null)}
        >
          <div className="relative max-w-4xl max-h-[90vh]" onClick={(e) => e.stopPropagation()}>
            <img
              src={previewImage}
              alt="Full size preview"
              className="max-w-full max-h-[90vh] object-contain rounded-lg"
            />
            <button
              onClick={() => setPreviewImage(null)}
              className="absolute top-2 right-2 rounded-full bg-black/60 p-1.5 text-white hover:bg-black/80 transition-colors"
            >
              <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
            <a
              href={previewImage}
              download
              className="absolute bottom-2 right-2 rounded bg-black/60 px-3 py-1.5 text-xs text-white hover:bg-black/80 transition-colors"
            >
              Download
            </a>
          </div>
        </div>
      )}
    </div>
  );
}
