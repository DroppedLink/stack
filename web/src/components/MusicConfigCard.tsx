import { useState, useEffect } from 'react';
import type { MusicConfigCard, LoRAModel } from '../types';
import { api } from '../api';

interface Props {
  card: MusicConfigCard;
  loras: LoRAModel[];
  onSelect: () => void;
  onUpdate: (config: MusicConfigCard['config']) => void;
  onDelete: () => void;
  onClone: () => void;
  onGenerate: () => void;
  onSchedule?: (scheduledFor: string) => void;
  onSendToLLM: () => void;
  onSavePreset: (name: string) => void;
}

export function MusicConfigCard({ card, loras, onSelect, onUpdate, onDelete, onClone, onGenerate, onSchedule, onSendToLLM, onSavePreset }: Props) {
  const [editing, setEditing] = useState(false);
  const [editConfig, setEditConfig] = useState(card.config);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [savingPreset, setSavingPreset] = useState(false);
  const [presetName, setPresetName] = useState('');
  const [audioError, setAudioError] = useState<string | null>(null);
  const [showSchedule, setShowSchedule] = useState(false);
  const [scheduledFor, setScheduledFor] = useState('');
  // Track which number fields are currently empty (user cleared them)
  const [emptyFields, setEmptyFields] = useState<Set<string>>(new Set());
  const [outputFormat, setOutputFormat] = useState<'mp3' | 'wav' | 'ogg' | 'flac'>(
    card.config.output_format ?? 'mp3'
  );

  // Clear audio error when a new generation starts
  useEffect(() => { setAudioError(null); }, [card.generationId]);

  // Sync output format from config
  useEffect(() => {
    setOutputFormat(card.config.output_format ?? 'mp3');
  }, [card.config.output_format]);

  function handleSave() {
    onUpdate(editConfig);
    setEditing(false);
    setEmptyFields(new Set());
  }

  function handleCancelEdit() {
    setEditConfig(card.config);
    setEditing(false);
    setEmptyFields(new Set());
  }

  const inputCls = 'w-full rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-2 py-1 text-xs text-gray-900 dark:text-gray-300 focus:border-gray-300 dark:focus:border-gray-600 focus:outline-none';

  const field = (label: string, key: keyof MusicConfigCard['config'], type: string = 'text', options?: { value: string; label: string }[]) => (
    <div className="space-y-1">
      <label className="text-xs text-gray-400 dark:text-gray-500">{label}</label>
      {type === 'textarea' ? (
        <textarea
          value={editConfig[key] as string}
          onChange={(e) => setEditConfig({ ...editConfig, [key]: e.target.value })}
          rows={4}
          className={inputCls}
        />
      ) : type === 'number' ? (
        <input
          type="number"
          value={emptyFields.has(key) ? '' : (editConfig[key] as number)}
          onChange={(e) => {
            const val = e.target.value;
            if (val === '') {
              setEmptyFields((prev) => new Set(prev).add(key));
              setEditConfig({ ...editConfig, [key]: 0 });
            } else {
              setEmptyFields((prev) => { const next = new Set(prev); next.delete(key); return next; });
              setEditConfig({
                ...editConfig,
                [key]: (key === 'guidance_scale' || key === 'fade_in' || key === 'fade_out') ? parseFloat(val) || 0 : parseInt(val) || 0,
              });
            }
          }}
          className={inputCls}
        />
      ) : type === 'checkbox' ? (
        <label className="flex items-center gap-2 py-1">
          <input
            type="checkbox"
            checked={editConfig[key] as boolean}
            onChange={(e) => setEditConfig({ ...editConfig, [key]: e.target.checked })}
            className="rounded border-gray-300 dark:border-gray-700"
          />
          <span className="text-xs text-gray-500 dark:text-gray-400">{label}</span>
        </label>
      ) : type === 'select' && options ? (
        <select
          value={editConfig[key] as string}
          onChange={(e) => setEditConfig({ ...editConfig, [key]: e.target.value })}
          className={inputCls}
        >
          {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      ) : (
        <input
          type="text"
          value={editConfig[key] as string}
          onChange={(e) => setEditConfig({ ...editConfig, [key]: e.target.value })}
          className={inputCls}
        />
      )}
    </div>
  );

  return (
    <div
      onClick={onSelect}
      className={`rounded-lg border p-3 transition-colors cursor-pointer ${
        card.selected
          ? 'border-violet-500 bg-violet-50 dark:bg-gray-800/80'
          : 'border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 hover:border-gray-300 dark:hover:border-gray-700'
      }`}
    >
      {/* Header */}
      <div className="flex items-center justify-between mb-2">
        <h3 className="text-sm font-medium truncate flex-1">{card.config.title || 'Untitled'}</h3>
        <span className="text-[10px] text-gray-400 dark:text-gray-600 ml-2 capitalize">{card.source}</span>
      </div>

      {editing ? (
        <div className="space-y-2 mb-3">
          {field('Title', 'title')}
          {field('Caption (sound description)', 'caption', 'textarea')}
          {field('Lyrics', 'lyrics', 'textarea')}
          <div className="grid grid-cols-2 gap-2">
            {field('Genre', 'genre')}
            {field('Sub-style', 'sub_style')}
            {field('Tempo (BPM)', 'tempo')}
            {field('Mood', 'mood')}
            {field('Key', 'key')}
            {field('Time Sig', 'time_signature')}
          </div>
          {field('Instrumentation', 'instrumentation')}
          {field('Vocal Description', 'vocal_description')}
          <div className="grid grid-cols-2 gap-2">
            {field('Duration (s)', 'duration', 'number')}
            {field('Language', 'language')}
          </div>
          {field('Instrumental', 'instrumental', 'checkbox')}
          <button
            onClick={(e) => { e.stopPropagation(); setShowAdvanced(!showAdvanced); }}
            className="text-xs text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-400"
          >
            {showAdvanced ? 'Hide' : 'Show'} advanced...
          </button>
          {showAdvanced && (
            <div className="grid grid-cols-2 gap-2">
              {field('Inference Steps', 'inference_steps', 'number')}
              {field('Guidance Scale', 'guidance_scale', 'number')}
              {field('Solver', 'solver', 'select', [
                { value: 'euler', label: 'Euler (fast)' },
                { value: 'heun', label: 'Heun (higher quality)' },
              ])}
              {field('Audio Bitrate', 'bitrate', 'select', [
                { value: '128k', label: '128 kbps' },
                { value: '192k', label: '192 kbps' },
                { value: '256k', label: '256 kbps' },
                { value: '320k', label: '320 kbps' },
              ])}
              {field('Negative Prompt', 'negative_prompt')}
              <div className="col-span-2 border-t border-gray-200 dark:border-gray-700 pt-2 mt-1">
                <span className="text-xs text-gray-400 dark:text-gray-500 uppercase tracking-wide">Style Model</span>
              </div>
              {field('Style LoRA', 'lora_name', 'select', [
                { value: '', label: 'None (base model)' },
                ...loras.map(l => ({ value: l.name, label: l.display_name })),
              ])}
              {field('LoRA Strength', 'lora_strength', 'number')}
              <div className="col-span-2 border-t border-gray-200 dark:border-gray-700 pt-2 mt-1">
                <span className="text-xs text-gray-400 dark:text-gray-500 uppercase tracking-wide">Output & Processing</span>
              </div>
              {field('Output Format', 'output_format', 'select', [
                { value: 'mp3', label: 'MP3' },
                { value: 'wav', label: 'WAV (lossless)' },
                { value: 'ogg', label: 'OGG' },
                { value: 'flac', label: 'FLAC (lossless)' },
              ])}
              <div className="space-y-1">
                <label className="text-xs text-gray-400 dark:text-gray-500">Seed (optional)</label>
                <input
                  type="number"
                  placeholder="Random"
                  value={editConfig.seed ?? ''}
                  onChange={(e) => {
                    const val = e.target.value;
                    setEditConfig({ ...editConfig, seed: val === '' ? undefined : parseInt(val) || 0 });
                  }}
                  className={inputCls}
                />
              </div>
              {field('Fade In (s)', 'fade_in', 'number')}
              {field('Fade Out (s)', 'fade_out', 'number')}
              {editConfig.lora_name && (() => {
                const selectedLora = loras.find(l => l.name === editConfig.lora_name);
                return selectedLora?.trigger_words ? (
                  <div className="col-span-2">
                    <label className="text-xs text-gray-400 dark:text-gray-500">Trigger Words</label>
                    <p className="text-xs text-gray-500 dark:text-gray-400 mt-0.5">{selectedLora.trigger_words}</p>
                  </div>
                ) : null;
              })()}
            </div>
          )}
          <div className="flex gap-2 pt-1">
            <button onClick={(e) => { e.stopPropagation(); handleSave(); }} className="rounded bg-violet-600 px-3 py-1 text-xs text-white hover:bg-violet-500">Save</button>
            <button onClick={(e) => { e.stopPropagation(); handleCancelEdit(); }} className="rounded bg-gray-200 dark:bg-gray-700 px-3 py-1 text-xs text-gray-700 dark:text-gray-300 hover:bg-gray-300 dark:hover:bg-gray-600">Cancel</button>
          </div>
        </div>
      ) : (
        <div className="space-y-1 text-xs text-gray-500 dark:text-gray-400 mb-3">
          {card.config.genre && <p><span className="text-gray-400 dark:text-gray-500">Genre:</span> {card.config.genre}{card.config.sub_style ? ` — ${card.config.sub_style}` : ''}</p>}
          {card.config.mood && <p><span className="text-gray-400 dark:text-gray-500">Mood:</span> {card.config.mood}</p>}
          {card.config.instrumentation && <p><span className="text-gray-400 dark:text-gray-500">Instruments:</span> {card.config.instrumentation}</p>}
          {card.config.vocal_description && <p><span className="text-gray-400 dark:text-gray-500">Vocals:</span> {card.config.vocal_description}</p>}
          <p>
            <span className="text-gray-400 dark:text-gray-500">Tempo:</span> {card.config.tempo} BPM
            {card.config.key ? ` · Key: ${card.config.key}` : ''}
            {card.config.time_signature ? ` · ${card.config.time_signature}` : ''}
            {' · '}<span className="text-gray-400 dark:text-gray-500">Duration:</span> {card.config.duration}s
            {card.config.instrumental ? ' · Instrumental' : ''}
          </p>
          {card.config.lora_name && (() => {
            const lora = loras.find(l => l.name === card.config.lora_name);
            return (
              <span className="mr-1 inline-flex items-center rounded-full bg-violet-100 dark:bg-violet-900/40 px-2 py-0.5 text-[10px] text-violet-700 dark:text-violet-300">
                {lora?.display_name ?? card.config.lora_name}
              </span>
            );
          })()}
          {card.config.lyrics && (
            <details className="mt-1">
              <summary className="cursor-pointer text-gray-400 dark:text-gray-500 hover:text-gray-500 dark:hover:text-gray-400">Lyrics ({card.config.lyrics.split('\n').length} lines)</summary>
              <pre className="mt-1 max-h-32 overflow-y-auto whitespace-pre-wrap text-gray-400 dark:text-gray-500 text-[11px]">{card.config.lyrics}</pre>
            </details>
          )}
        </div>
      )}

      {/* Actions */}
      <div className="flex items-center gap-1.5 border-t border-gray-200 dark:border-gray-800 pt-2">
        {card.generating ? (
          <span className="flex items-center gap-1.5 text-xs text-violet-600 dark:text-violet-400">
            <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-violet-600 dark:border-violet-400 border-t-transparent" />
            Generating...
          </span>
        ) : (
          <>
            {card.generationId && (
              <div>
                <audio controls className="h-7 w-full max-w-[200px]" preload="none" onError={() => setAudioError('Failed to load audio')}>
                  <source src={`/api/v1/music/generate/${card.generationId}/audio?output_format=${outputFormat}`} type={outputFormat === 'wav' ? 'audio/wav' : outputFormat === 'ogg' ? 'audio/ogg' : outputFormat === 'flac' ? 'audio/flac' : 'audio/mpeg'} />
                </audio>
                <img
                  src={api.getMusicWaveformUrl(card.generationId!)}
                  alt="Waveform"
                  className="mt-1 h-10 w-full max-w-[200px] rounded"
                  onError={(e) => { (e.target as HTMLImageElement).style.display = 'none'; }}
                />
                {audioError && <p className="text-[10px] text-red-600 dark:text-red-400 mt-0.5">{audioError}</p>}
              </div>
            )}
            <button
              onClick={(e) => { e.stopPropagation(); onGenerate(); }}
              className="rounded bg-violet-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-violet-500 transition-colors"
            >
              Generate
            </button>
            {onSchedule && (
              <div className="relative">
                <button
                  onClick={(e) => { e.stopPropagation(); setShowSchedule(!showSchedule); }}
                  className="rounded bg-violet-600 px-1.5 py-1 text-xs text-white hover:bg-violet-500 border-l border-violet-500"
                  title="Schedule for later"
                >
                  ▾
                </button>
                {showSchedule && (
                  <div className="absolute left-0 top-full mt-1 z-10 rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-2 shadow-lg" onClick={(e) => e.stopPropagation()}>
                    <label className="text-[10px] text-gray-500 dark:text-gray-400 block mb-1">Schedule for:</label>
                    <input
                      type="datetime-local"
                      value={scheduledFor}
                      onChange={(e) => setScheduledFor(e.target.value)}
                      className="w-full rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 px-2 py-1 text-xs text-gray-900 dark:text-gray-300 focus:border-violet-500 focus:outline-none"
                    />
                    <button
                      onClick={() => {
                        if (scheduledFor) {
                          onSchedule(new Date(scheduledFor).toISOString());
                          setShowSchedule(false);
                          setScheduledFor('');
                        }
                      }}
                      disabled={!scheduledFor}
                      className="mt-1.5 w-full rounded bg-violet-600 px-2 py-1 text-xs text-white hover:bg-violet-500 disabled:opacity-50"
                    >
                      Schedule
                    </button>
                  </div>
                )}
              </div>
            )}
            <button onClick={(e) => { e.stopPropagation(); setEditing(!editing); if (!editing) setEditConfig(card.config); }} className="rounded px-2 py-1 text-xs text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors">
              {editing ? 'View' : 'Edit'}
            </button>
            <button onClick={(e) => { e.stopPropagation(); onClone(); }} className="rounded px-2 py-1 text-xs text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors">
              Clone
            </button>
            <button onClick={(e) => { e.stopPropagation(); onSendToLLM(); }} className="rounded px-2 py-1 text-xs text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors">
              Send to LLM
            </button>
            {savingPreset ? (
              <div className="flex items-center gap-1">
                <input
                  type="text"
                  value={presetName}
                  onChange={(e) => setPresetName(e.target.value)}
                  placeholder="Preset name..."
                  className="w-24 rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-1.5 py-0.5 text-xs text-gray-900 dark:text-gray-300 focus:border-violet-500 focus:outline-none"
                  autoFocus
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && presetName.trim()) {
                      onSavePreset(presetName.trim());
                      setSavingPreset(false);
                      setPresetName('');
                    }
                    if (e.key === 'Escape') {
                      setSavingPreset(false);
                      setPresetName('');
                    }
                  }}
                />
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    if (presetName.trim()) {
                      onSavePreset(presetName.trim());
                      setSavingPreset(false);
                      setPresetName('');
                    }
                  }}
                  className="rounded bg-violet-600 px-1.5 py-0.5 text-xs text-white hover:bg-violet-500"
                >
                  Save
                </button>
                <button
                  onClick={(e) => { e.stopPropagation(); setSavingPreset(false); setPresetName(''); }}
                  className="rounded px-1.5 py-0.5 text-xs text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200"
                >
                  x
                </button>
              </div>
            ) : (
              <button onClick={(e) => { e.stopPropagation(); setPresetName(card.config.title || ''); setSavingPreset(true); }} className="rounded px-2 py-1 text-xs text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors">
                Save Preset
              </button>
            )}
            {confirmDelete ? (
              <div className="ml-auto flex gap-1">
                <button onClick={(e) => { e.stopPropagation(); onDelete(); setConfirmDelete(false); }} className="rounded bg-red-100 dark:bg-red-900/60 px-2 py-1 text-xs text-red-700 dark:text-red-300 hover:bg-red-200 dark:hover:bg-red-900">Confirm</button>
                <button onClick={(e) => { e.stopPropagation(); setConfirmDelete(false); }} className="rounded px-2 py-1 text-xs text-gray-500 dark:text-gray-400">Cancel</button>
              </div>
            ) : (
              <button onClick={(e) => { e.stopPropagation(); setConfirmDelete(true); }} className="ml-auto rounded px-2 py-1 text-xs text-gray-400 dark:text-gray-500 hover:text-red-600 dark:hover:text-red-400 transition-colors">
                Delete
              </button>
            )}
          </>
        )}
      </div>
    </div>
  );
}
