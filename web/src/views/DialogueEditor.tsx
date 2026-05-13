import { useState } from 'react';
import type { VoicePreset } from '../types';

interface DialogueLine {
  speaker: string;
  text: string;
}

export function DialogueEditor({ ttsRunning, presets }: { ttsRunning: boolean; presets: VoicePreset[] }) {
  const [script, setScript] = useState('');
  const [speakerMap, setSpeakerMap] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState<{ speakers: string[]; line_count: number; lines: DialogueLine[] } | null>(null);
  const [generating, setGenerating] = useState(false);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [error, setError] = useState('');

  const analyzeScript = async () => {
    try {
      const resp = await fetch('/api/v1/voice/dialogue/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ script, speaker_presets: speakerMap }),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({ detail: 'Failed' }));
        throw new Error(err.detail || 'Failed');
      }
      const data = await resp.json();
      setPreview(data);
      // Initialize speaker map with empty presets
      const newMap: Record<string, string> = {};
      for (const s of data.speakers) {
        newMap[s] = speakerMap[s] || '';
      }
      setSpeakerMap(newMap);
    } catch (e: any) {
      setError(e.message);
    }
  };

  const generate = async () => {
    if (!ttsRunning) return;
    setGenerating(true);
    setError('');
    if (audioUrl) URL.revokeObjectURL(audioUrl);
    setAudioUrl(null);
    try {
      const resp = await fetch('/api/v1/voice/dialogue', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          script,
          speaker_presets: speakerMap,
        }),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({ detail: 'Failed' }));
        throw new Error(err.detail || 'Failed');
      }
      const blob = await resp.blob();
      setAudioUrl(URL.createObjectURL(blob));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setGenerating(false);
    }
  };

  if (!ttsRunning) {
    return <div className="flex flex-1 items-center justify-center text-gray-500 text-sm">Start F5-TTS to use dialogue generation.</div>;
  }

  return (
    <div className="flex-1 flex flex-col gap-3">
      <h3 className="text-xs font-medium text-gray-400 uppercase tracking-wide">Multi-Speaker Dialogue</h3>
      <p className="text-[10px] text-gray-600">Write dialogue using [Speaker Name]: Their line format. Each speaker can be assigned a different voice preset.</p>

      {/* Script editor */}
      <textarea
        value={script}
        onChange={e => { setScript(e.target.value); setPreview(null); }}
        placeholder={"[Alice]: Hello! How are you today?\n[Bob]: I'm doing great, thanks for asking.\n[Alice]: Want to grab some coffee?\n[Bob]: That sounds wonderful!"}
        rows={8}
        className="w-full rounded-lg border border-gray-700 bg-gray-900 px-3 py-2 text-xs font-mono placeholder-gray-600 focus:border-indigo-500 focus:outline-none resize-none flex-1"
      />

      {/* Preview / Speaker mapping */}
      {preview && (
        <div className="rounded-lg border border-gray-800 bg-gray-900/50 p-3 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs text-gray-400">{preview.line_count} lines, {preview.speakers.length} speakers</span>
          </div>
          <div className="space-y-1.5">
            {preview.speakers.map(speaker => (
              <div key={speaker} className="flex items-center gap-2">
                <span className="text-xs text-gray-300 w-24 font-medium">{speaker}</span>
                <span className="text-gray-600 text-xs">→</span>
                <select
                  value={speakerMap[speaker] || ''}
                  onChange={e => setSpeakerMap(m => ({ ...m, [speaker]: e.target.value }))}
                  className="flex-1 rounded border border-gray-700 bg-gray-800 px-2 py-1 text-xs text-gray-300 focus:border-indigo-500 focus:outline-none"
                >
                  <option value="">Default voice</option>
                  {presets.map(p => (
                    <option key={p.id} value={p.id}>{p.name}</option>
                  ))}
                </select>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Controls */}
      <div className="flex items-center gap-3">
        <button onClick={analyzeScript} disabled={!script.trim()} className="rounded border border-gray-700 bg-gray-800 px-3 py-1.5 text-xs text-gray-300 hover:border-gray-600 disabled:opacity-50">
          Analyze
        </button>
        {preview && (
          <button onClick={generate} disabled={generating} className="rounded bg-indigo-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50">
            {generating ? 'Generating...' : `Generate ${preview.line_count} Lines`}
          </button>
        )}
      </div>

      {error && <div className="rounded border border-red-500/30 bg-red-500/5 p-2 text-xs text-red-400">{error}</div>}

      {/* Output */}
      {audioUrl && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3 flex items-center gap-3">
          <audio src={audioUrl} controls className="flex-1 h-8" />
          <a href={audioUrl} download="dialogue.wav" className="rounded px-2 py-1 text-xs bg-gray-800 border border-gray-700 hover:border-gray-600">Save</a>
        </div>
      )}
    </div>
  );
}
