import { useState, useEffect } from 'react';
import type { ImagePreset } from '../types';
import { api } from '../api';

interface Props {
  imageModelRunning: boolean;
  imageModelName: string;
  onStartModel: () => void;
  onAdvancedMode: (config: import('../types').ImageConfig) => void;
  onLoadPreset: (preset: ImagePreset) => void;
  onToggleGallery: () => void;
  showGallery: boolean;
  currentConfig: import('../types').ImageConfig;
}

export function ImageWizardToolbar({
  imageModelRunning,
  imageModelName,
  onStartModel,
  onAdvancedMode,
  onLoadPreset,
  onToggleGallery,
  showGallery,
  currentConfig,
}: Props) {
  const [presets, setPresets] = useState<ImagePreset[]>([]);
  const [showPresets, setShowPresets] = useState(false);

  useEffect(() => {
    api.listImagePresets().then(setPresets).catch(() => {});
  }, []);

  return (
    <div className="flex items-center justify-between border-b border-gray-200 dark:border-gray-800 px-4 py-2">
      <div className="flex items-center gap-3">
        {/* Presets dropdown */}
        <div className="relative">
          <button
            onClick={() => setShowPresets(!showPresets)}
            className="rounded px-3 py-1 text-xs text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
          >
            Presets ({presets.length})
          </button>
          {showPresets && (
            <div className="absolute left-0 top-full z-10 mt-1 w-56 rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 py-1 shadow-lg">
              {presets.length === 0 ? (
                <p className="px-3 py-2 text-xs text-gray-400 dark:text-gray-500">No saved presets</p>
              ) : (
                presets.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => {
                      onLoadPreset(p);
                      setShowPresets(false);
                    }}
                    className="w-full px-3 py-1.5 text-left text-xs text-gray-700 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800"
                  >
                    {p.name}
                    <span className="ml-1 text-gray-400 dark:text-gray-600">
                      — {p.config.width}x{p.config.height}
                    </span>
                  </button>
                ))
              )}
            </div>
          )}
        </div>
      </div>

      <div className="flex items-center gap-3">
        {/* Model status */}
        <div className="flex items-center gap-1.5">
          <span className={`inline-block h-2 w-2 rounded-full ${imageModelRunning ? 'bg-emerald-500 dark:bg-emerald-400' : 'bg-gray-400 dark:bg-gray-600'}`} />
          <span className="text-xs text-gray-400 dark:text-gray-500">
            {imageModelRunning ? `${imageModelName} ready` : 'No image model'}
          </span>
          {!imageModelRunning && (
            <button onClick={onStartModel} className="ml-1 rounded bg-pink-600 px-2 py-0.5 text-xs text-white hover:bg-pink-500">
              Start
            </button>
          )}
        </div>

        <button
          onClick={() => onAdvancedMode(currentConfig)}
          className="rounded px-3 py-1 text-xs text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors border border-gray-200 dark:border-gray-800"
        >
          Advanced
        </button>

        <button
          onClick={onToggleGallery}
          className={`rounded px-3 py-1 text-xs transition-colors border ${
            showGallery
              ? 'border-pink-500 bg-pink-500/10 text-pink-700 dark:text-pink-300'
              : 'border-gray-200 dark:border-gray-800 text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-800'
          }`}
        >
          Gallery
        </button>
      </div>
    </div>
  );
}
