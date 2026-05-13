import { useState } from 'react';
import type { MusicConfigCard } from '../types';

interface Props {
  card: MusicConfigCard;
  onSelect: () => void;
  onUpdate: (config: MusicConfigCard['config']) => void;
  onDelete: () => void;
  onClone: () => void;
  onGenerate: () => void;
  onSendToLLM: () => void;
}

export function MusicConfigCard({ card, onSelect, onUpdate, onDelete, onClone, onGenerate, onSendToLLM }: Props) {
  const [editing, setEditing] = useState(false);
  const [editConfig, setEditConfig] = useState(card.config);
  const [confirmDelete, setConfirmDelete] = useState(false);

  function handleSave() {
    onUpdate(editConfig);
    setEditing(false);
  }

  function handleCancelEdit() {
    setEditConfig(card.config);
    setEditing(false);
  }

  const field = (label: string, key: keyof MusicConfigCard['config'], type: string = 'text') => (
    <div className="space-y-1">
      <label className="text-xs text-gray-500">{label}</label>
      {type === 'textarea' ? (
        <textarea
          value={editConfig[key] as string}
          onChange={(e) => setEditConfig({ ...editConfig, [key]: e.target.value })}
          rows={4}
          className="w-full rounded border border-gray-700 bg-gray-800 px-2 py-1 text-xs text-gray-300 focus:border-gray-600 focus:outline-none"
        />
      ) : type === 'number' ? (
        <input
          type="number"
          value={editConfig[key] as number}
          onChange={(e) => setEditConfig({ ...editConfig, [key]: parseInt(e.target.value) || 0 })}
          className="w-full rounded border border-gray-700 bg-gray-800 px-2 py-1 text-xs text-gray-300 focus:border-gray-600 focus:outline-none"
        />
      ) : (
        <input
          type="text"
          value={editConfig[key] as string}
          onChange={(e) => setEditConfig({ ...editConfig, [key]: e.target.value })}
          className="w-full rounded border border-gray-700 bg-gray-800 px-2 py-1 text-xs text-gray-300 focus:border-gray-600 focus:outline-none"
        />
      )}
    </div>
  );

  return (
    <div
      onClick={onSelect}
      className={`rounded-lg border p-3 transition-colors cursor-pointer ${
        card.selected
          ? 'border-violet-500 bg-gray-800/80'
          : 'border-gray-800 bg-gray-900 hover:border-gray-700'
      }`}
    >
      {/* Header */}
      <div className="flex items-center justify-between mb-2">
        <h3 className="text-sm font-medium truncate flex-1">{card.config.title || 'Untitled'}</h3>
        <span className="text-[10px] text-gray-600 ml-2 capitalize">{card.source}</span>
      </div>

      {editing ? (
        <div className="space-y-2 mb-3">
          {field('Title', 'title')}
          {field('Lyrics', 'lyrics', 'textarea')}
          <div className="grid grid-cols-2 gap-2">
            {field('Genre', 'genre')}
            {field('Sub-style', 'sub_style')}
            {field('Tempo (BPM)', 'tempo')}
            {field('Mood', 'mood')}
          </div>
          {field('Instrumentation', 'instrumentation')}
          <div className="grid grid-cols-2 gap-2">
            {field('Duration (s)', 'duration', 'number')}
            {field('Language', 'language')}
          </div>
          <div className="flex gap-2 pt-1">
            <button onClick={(e) => { e.stopPropagation(); handleSave(); }} className="rounded bg-violet-600 px-3 py-1 text-xs text-white hover:bg-violet-500">Save</button>
            <button onClick={(e) => { e.stopPropagation(); handleCancelEdit(); }} className="rounded bg-gray-700 px-3 py-1 text-xs text-gray-300 hover:bg-gray-600">Cancel</button>
          </div>
        </div>
      ) : (
        <div className="space-y-1 text-xs text-gray-400 mb-3">
          {card.config.genre && <p><span className="text-gray-500">Genre:</span> {card.config.genre}{card.config.sub_style ? ` — ${card.config.sub_style}` : ''}</p>}
          {card.config.mood && <p><span className="text-gray-500">Mood:</span> {card.config.mood}</p>}
          {card.config.instrumentation && <p><span className="text-gray-500">Instruments:</span> {card.config.instrumentation}</p>}
          <p><span className="text-gray-500">Tempo:</span> {card.config.tempo} BPM &middot; <span className="text-gray-500">Duration:</span> {card.config.duration}s</p>
          {card.config.lyrics && (
            <details className="mt-1">
              <summary className="cursor-pointer text-gray-500 hover:text-gray-400">Lyrics ({card.config.lyrics.split('\n').length} lines)</summary>
              <pre className="mt-1 max-h-32 overflow-y-auto whitespace-pre-wrap text-gray-500 text-[11px]">{card.config.lyrics}</pre>
            </details>
          )}
        </div>
      )}

      {/* Actions */}
      <div className="flex items-center gap-1.5 border-t border-gray-800 pt-2">
        {card.generating ? (
          <span className="flex items-center gap-1.5 text-xs text-violet-400">
            <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-violet-400 border-t-transparent" />
            Generating...
          </span>
        ) : (
          <>
            <button
              onClick={(e) => { e.stopPropagation(); onGenerate(); }}
              className="rounded bg-violet-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-violet-500 transition-colors"
            >
              Generate
            </button>
            <button onClick={(e) => { e.stopPropagation(); setEditing(!editing); if (!editing) setEditConfig(card.config); }} className="rounded px-2 py-1 text-xs text-gray-400 hover:text-gray-200 hover:bg-gray-800 transition-colors">
              {editing ? 'View' : 'Edit'}
            </button>
            <button onClick={(e) => { e.stopPropagation(); onClone(); }} className="rounded px-2 py-1 text-xs text-gray-400 hover:text-gray-200 hover:bg-gray-800 transition-colors">
              Clone
            </button>
            <button onClick={(e) => { e.stopPropagation(); onSendToLLM(); }} className="rounded px-2 py-1 text-xs text-gray-400 hover:text-gray-200 hover:bg-gray-800 transition-colors">
              Send to LLM
            </button>
            {confirmDelete ? (
              <div className="ml-auto flex gap-1">
                <button onClick={(e) => { e.stopPropagation(); onDelete(); setConfirmDelete(false); }} className="rounded bg-red-900/60 px-2 py-1 text-xs text-red-300 hover:bg-red-900">Confirm</button>
                <button onClick={(e) => { e.stopPropagation(); setConfirmDelete(false); }} className="rounded px-2 py-1 text-xs text-gray-400">Cancel</button>
              </div>
            ) : (
              <button onClick={(e) => { e.stopPropagation(); setConfirmDelete(true); }} className="ml-auto rounded px-2 py-1 text-xs text-gray-500 hover:text-red-400 transition-colors">
                Delete
              </button>
            )}
          </>
        )}
      </div>
    </div>
  );
}
