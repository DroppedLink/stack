import { useState, useEffect } from 'react';
import type { MusicPreset } from '../types';
import { api } from '../api';
import { useToast } from './Toast';

const LANGUAGES = ['English', 'Spanish', 'French', 'German', 'Japanese', 'Korean', 'Chinese', 'Portuguese', 'Italian', 'Other'];

interface Props {
  language: string;
  onLanguageChange: (lang: string) => void;
  onLoadPreset: (preset: MusicPreset) => void;
  onManualMode: () => void;
  aceStepRunning: boolean;
  onStartAceStep: () => void;
  showLibrary: boolean;
  onToggleLibrary: () => void;
  cardCount?: number;
  onBatchGenerate?: () => void;
  batchGenerating?: boolean;
}

export function MusicToolbar({ language, onLanguageChange, onLoadPreset, onManualMode, aceStepRunning, onStartAceStep, showLibrary, onToggleLibrary, cardCount = 0, onBatchGenerate, batchGenerating = false }: Props) {
  const [presets, setPresets] = useState<MusicPreset[]>([]);
  const [showPresets, setShowPresets] = useState(false);
  const { addToast } = useToast();

  useEffect(() => {
    api.listMusicPresets().then(setPresets).catch((e) => {
      console.error('Failed to load presets:', e);
      addToast('Failed to load presets.', 'error');
      setPresets([]);
    });
  }, []);

  return (
    <div className="flex items-center justify-between border-b border-gray-200 dark:border-gray-800 px-4 py-2">
      <div className="flex items-center gap-3">
        <select
          value={language}
          onChange={(e) => {
            onLanguageChange(e.target.value);
            localStorage.setItem('music-language', e.target.value);
          }}
          className="rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-2 py-1 text-xs text-gray-700 dark:text-gray-300 focus:border-gray-300 dark:focus:border-gray-600 focus:outline-none"
        >
          {LANGUAGES.map((l) => (
            <option key={l} value={l}>{l}</option>
          ))}
        </select>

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
                    onClick={() => { onLoadPreset(p); setShowPresets(false); }}
                    className="w-full px-3 py-1.5 text-left text-xs text-gray-700 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800"
                  >
                    {p.name}
                    <span className="ml-1 text-gray-400 dark:text-gray-600">— {p.config.genre || 'No genre'}</span>
                  </button>
                ))
              )}
            </div>
          )}
        </div>
      </div>

      <div className="flex items-center gap-3">
        <div className="flex items-center gap-1.5">
          <span className={`inline-block h-2 w-2 rounded-full ${aceStepRunning ? 'bg-emerald-500 dark:bg-emerald-400' : 'bg-gray-400 dark:bg-gray-600'}`} />
          <span className="text-xs text-gray-400 dark:text-gray-500">{aceStepRunning ? 'ACE-Step ready' : 'ACE-Step off'}</span>
          {!aceStepRunning && (
            <button onClick={onStartAceStep} className="ml-1 rounded bg-violet-600 px-2 py-0.5 text-xs text-white hover:bg-violet-500">
              Start
            </button>
          )}
        </div>

        {cardCount >= 2 && onBatchGenerate && (
          <button
            onClick={onBatchGenerate}
            disabled={batchGenerating || !aceStepRunning}
            className="rounded bg-violet-600 px-3 py-1 text-xs text-white hover:bg-violet-500 disabled:opacity-50 transition-colors"
          >
            {batchGenerating ? 'Starting...' : `Batch (${cardCount})`}
          </button>
        )}

        <button
          onClick={onManualMode}
          className="rounded px-3 py-1 text-xs text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors border border-gray-200 dark:border-gray-800"
        >
          Manual Mode
        </button>

        <button
          onClick={onToggleLibrary}
          className={`rounded px-3 py-1 text-xs transition-colors border ${
            showLibrary
              ? 'border-violet-500 bg-violet-500/10 text-violet-700 dark:text-violet-300'
              : 'border-gray-200 dark:border-gray-800 text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-800'
          }`}
        >
          Library
        </button>
      </div>
    </div>
  );
}
