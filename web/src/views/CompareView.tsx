import { useState } from 'react';
import type { VoicePreset } from '../types';

export function CompareView({ ttsRunning, presets }: { ttsRunning: boolean; presets: VoicePreset[] }) {
  const [text, setText] = useState('The quick brown fox jumps over the lazy dog.');
  const [presetA, setPresetA] = useState('');
  const [presetB, setPresetB] = useState('');
  const [audioA, setAudioA] = useState<string | null>(null);
  const [audioB, setAudioB] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);
  const [blindMode, setBlindMode] = useState(false);
  const [revealed, setRevealed] = useState(false);
  const [shuffled, setShuffled] = useState<'ab' | 'ba'>('ab');
  const [error, setError] = useState('');

  const generate = async () => {
    if (!ttsRunning || !presetA || !presetB || !text.trim()) return;
    setGenerating(true);
    setError('');
    setRevealed(false);
    if (audioA) URL.revokeObjectURL(audioA);
    if (audioB) URL.revokeObjectURL(audioB);
    setAudioA(null);
    setAudioB(null);

    // Randomly shuffle for blind mode
    const order = Math.random() > 0.5 ? 'ab' : 'ba' as const;
    setShuffled(order);

    try {
      const [respA, respB] = await Promise.all([
        fetch(`/api/v1/voice/compare/${presetA}`, { method: 'POST', body: (() => { const f = new FormData(); f.append('text', text); return f; })() }),
        fetch(`/api/v1/voice/compare/${presetB}`, { method: 'POST', body: (() => { const f = new FormData(); f.append('text', text); return f; })() }),
      ]);
      if (!respA.ok || !respB.ok) throw new Error('Generation failed');
      const [blobA, blobB] = await Promise.all([respA.blob(), respB.blob()]);
      setAudioA(URL.createObjectURL(blobA));
      setAudioB(URL.createObjectURL(blobB));
    } catch (e: any) {
      setError(e.message || 'Generation failed');
    } finally {
      setGenerating(false);
    }
  };

  const presetName = (id: string) => presets.find(p => p.id === id)?.name || id;

  const firstId = shuffled === 'ab' ? presetA : presetB;
  const secondId = shuffled === 'ab' ? presetB : presetA;
  const firstAudio = shuffled === 'ab' ? audioA : audioB;
  const secondAudio = shuffled === 'ab' ? audioB : audioA;

  if (!ttsRunning) {
    return <div className="flex flex-1 items-center justify-center text-gray-500 text-sm">Start F5-TTS to use A/B Compare.</div>;
  }

  return (
    <div className="flex-1 flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <h3 className="text-xs font-medium text-gray-400 uppercase tracking-wide">A/B Compare</h3>
        <label className="flex items-center gap-1.5 text-xs text-gray-500 cursor-pointer">
          <input type="checkbox" checked={blindMode} onChange={e => setBlindMode(e.target.checked)} className="accent-indigo-500" />
          Blind mode
        </label>
      </div>

      {/* Text */}
      <textarea value={text} onChange={e => setText(e.target.value)} placeholder="Enter text to compare..." rows={2} className="w-full rounded border border-gray-700 bg-gray-900 px-3 py-2 text-sm placeholder-gray-600 focus:border-indigo-500 focus:outline-none resize-none" />

      {/* Preset selectors */}
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="text-[10px] text-gray-500 mb-0.5 block">Voice A</label>
          <select value={presetA} onChange={e => setPresetA(e.target.value)} className="w-full rounded border border-gray-700 bg-gray-800 px-2 py-1.5 text-xs text-gray-300 focus:border-indigo-500 focus:outline-none">
            <option value="">Select voice...</option>
            {presets.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </div>
        <div>
          <label className="text-[10px] text-gray-500 mb-0.5 block">Voice B</label>
          <select value={presetB} onChange={e => setPresetB(e.target.value)} className="w-full rounded border border-gray-700 bg-gray-800 px-2 py-1.5 text-xs text-gray-300 focus:border-indigo-500 focus:outline-none">
            <option value="">Select voice...</option>
            {presets.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </div>
      </div>

      <button onClick={generate} disabled={generating || !presetA || !presetB || !text.trim()} className="rounded bg-indigo-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50 w-fit">
        {generating ? 'Generating...' : 'Compare'}
      </button>

      {error && <div className="text-xs text-red-400">{error}</div>}

      {/* Results */}
      {(audioA || audioB) && (
        <div className="grid grid-cols-2 gap-3">
          <div className="rounded-lg border border-blue-500/30 bg-blue-500/5 p-3 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-blue-400">A</span>
              {!blindMode || revealed ? (
                <span className="text-[10px] text-blue-300">{presetName(firstId)}</span>
              ) : (
                <span className="text-[10px] text-gray-500">Hidden</span>
              )}
            </div>
            {firstAudio && <audio src={firstAudio} controls className="w-full h-8" />}
          </div>
          <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-emerald-400">B</span>
              {!blindMode || revealed ? (
                <span className="text-[10px] text-emerald-300">{presetName(secondId)}</span>
              ) : (
                <span className="text-[10px] text-gray-500">Hidden</span>
              )}
            </div>
            {secondAudio && <audio src={secondAudio} controls className="w-full h-8" />}
          </div>
        </div>
      )}

      {blindMode && (audioA || audioB) && !revealed && (
        <button onClick={() => setRevealed(true)} className="rounded border border-yellow-600 bg-yellow-500/10 px-3 py-1.5 text-xs text-yellow-400 hover:bg-yellow-500/20 w-fit">
          Reveal Voices
        </button>
      )}
    </div>
  );
}
