import { useState, useEffect } from 'react';
import type { MusicPreset } from '../types';
import { api } from '../api';

const LANGUAGES = ['English', 'Spanish', 'French', 'German', 'Japanese', 'Korean', 'Chinese', 'Portuguese', 'Italian', 'Other'];

interface Props {
  language: string;
  onLanguageChange: (lang: string) => void;
  onLoadPreset: (preset: MusicPreset) => void;
  onManualMode: () => void;
  aceStepRunning: boolean;
  onStartAceStep: () => void;
}

export function MusicToolbar({ language, onLanguageChange, onLoadPreset, onManualMode, aceStepRunning, onStartAceStep }: Props) {
  const [presets, setPresets] = useState<MusicPreset[]>([]);
  const [showPresets, setShowPresets] = useState(false);

  useEffect(() => {
    api.listMusicPresets().then(setPresets).catch(() => {});
  }, []);

  return (
    <div className="flex items-center justify-between border-b border-gray-800 px-4 py-2">
      <div className="flex items-center gap-3">
        <select
          value={language}
          onChange={(e) => {
            onLanguageChange(e.target.value);
            localStorage.setItem('music-language', e.target.value);
          }}
          className="rounded border border-gray-700 bg-gray-800 px-2 py-1 text-xs text-gray-300 focus:border-gray-600 focus:outline-none"
        >
          {LANGUAGES.map((l) => (
            <option key={l} value={l}>{l}</option>
          ))}
        </select>

        <div className="relative">
          <button
            onClick={() => setShowPresets(!showPresets)}
            className="rounded px-3 py-1 text-xs text-gray-400 hover:text-gray-200 hover:bg-gray-800 transition-colors"
          >
            Presets ({presets.length})
          </button>
          {showPresets && (
            <div className="absolute left-0 top-full z-10 mt-1 w-56 rounded-lg border border-gray-700 bg-gray-900 py-1 shadow-lg">
              {presets.length === 0 ? (
                <p className="px-3 py-2 text-xs text-gray-500">No saved presets</p>
              ) : (
                presets.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => { onLoadPreset(p); setShowPresets(false); }}
                    className="w-full px-3 py-1.5 text-left text-xs text-gray-300 hover:bg-gray-800"
                  >
                    {p.name}
                    <span className="ml-1 text-gray-600">— {p.config.genre || 'No genre'}</span>
                  </button>
                ))
              )}
            </div>
          )}
        </div>
      </div>

      <div className="flex items-center gap-3">
        <div className="flex items-center gap-1.5">
          <span className={`inline-block h-2 w-2 rounded-full ${aceStepRunning ? 'bg-emerald-400' : 'bg-gray-600'}`} />
          <span className="text-xs text-gray-500">{aceStepRunning ? 'ACE-Step ready' : 'ACE-Step off'}</span>
          {!aceStepRunning && (
            <button onClick={onStartAceStep} className="ml-1 rounded bg-violet-600 px-2 py-0.5 text-xs text-white hover:bg-violet-500">
              Start
            </button>
          )}
        </div>

        <button
          onClick={onManualMode}
          className="rounded px-3 py-1 text-xs text-gray-400 hover:text-gray-200 hover:bg-gray-800 transition-colors border border-gray-800"
        >
          Manual Mode
        </button>
      </div>
    </div>
  );
}
