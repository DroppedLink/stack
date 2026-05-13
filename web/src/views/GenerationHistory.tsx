import { useEffect, useState } from 'react';
import { api } from '../api';
import type { GenerationRecord } from '../types';

export function GenerationHistory() {
  const [records, setRecords] = useState<GenerationRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [playing, setPlaying] = useState<string | null>(null);
  const [filterStarred, setFilterStarred] = useState(false);
  const audioRef = useState<HTMLAudioElement | null>(null)[0];
  const [audioEl, setAudioEl] = useState<HTMLAudioElement | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const recs = await api.listHistory(filterStarred);
      setRecords(recs);
    } catch (e) {
      console.error('Failed to load history:', e);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, [filterStarred]);

  const play = async (id: string) => {
    if (playing === id) {
      audioEl?.pause();
      setPlaying(null);
      return;
    }
    try {
      const { blob } = await api.getHistoryAudio(id);
      const url = URL.createObjectURL(blob);
      const a = new Audio(url);
      a.onended = () => setPlaying(null);
      audioEl?.pause();
      setAudioEl(a);
      a.play();
      setPlaying(id);
    } catch (e) {
      console.error('Failed to play:', e);
    }
  };

  const toggleStar = async (id: string, starred: boolean) => {
    await api.updateHistory(id, { starred: !starred });
    load();
  };

  const del = async (id: string) => {
    if (!confirm('Delete this generation?')) return;
    await api.deleteHistory(id);
    load();
  };

  const regenerate = async (id: string) => {
    try {
      await api.regenerateHistory(id);
      load();
    } catch (e) {
      console.error('Regenerate failed:', e);
    }
  };

  const fmtDate = (iso: string) => {
    try {
      return new Date(iso).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
    } catch { return iso; }
  };

  const fmtDur = (s: number) => {
    if (!s) return '';
    const m = Math.floor(s / 60);
    const sec = (s % 60).toFixed(1);
    return `${m}:${sec.padStart(4, '0')}`;
  };

  if (loading) return <div className="text-center text-gray-500 py-8 text-xs">Loading history...</div>;

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="text-xs font-medium text-gray-400 uppercase tracking-wide">Generation History</h3>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setFilterStarred(!filterStarred)}
            className={`text-[10px] px-2 py-1 rounded border ${filterStarred ? 'border-yellow-600 text-yellow-400 bg-yellow-500/10' : 'border-gray-700 text-gray-500'}`}
          >
            {filterStarred ? 'Starred Only' : 'All'}
          </button>
          <button onClick={load} className="text-[10px] text-gray-500 hover:text-gray-300 px-2 py-1">Refresh</button>
        </div>
      </div>

      {records.length === 0 && (
        <p className="text-gray-600 text-xs text-center py-4">No generations yet. Generate some speech to see history here.</p>
      )}

      <div className="space-y-1.5 max-h-[500px] overflow-y-auto pr-1">
        {records.map((r) => (
          <div key={r.id} className="rounded border border-gray-800 bg-gray-900/50 p-2.5 flex items-start gap-2.5 group">
            <button onClick={() => play(r.id)} className="mt-0.5 shrink-0">
              <span className={`inline-block w-6 h-6 rounded-full border text-center leading-6 text-[10px] ${playing === r.id ? 'border-indigo-500 text-indigo-400 bg-indigo-500/10' : 'border-gray-700 text-gray-500 hover:border-gray-600'}`}>
                {playing === r.id ? '⏸' : '▶'}
              </span>
            </button>
            <div className="flex-1 min-w-0">
              <p className="text-xs text-gray-300 truncate">{r.text}</p>
              <div className="flex items-center gap-2 mt-0.5">
                <span className="text-[10px] text-gray-600">{fmtDate(r.created_at)}</span>
                {r.duration_seconds > 0 && <span className="text-[10px] text-gray-600">{fmtDur(r.duration_seconds)}</span>}
                {r.preset_id && <span className="text-[10px] text-indigo-500/60">{r.preset_id}</span>}
              </div>
            </div>
            <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
              <button onClick={() => toggleStar(r.id, r.starred)} className={`text-[10px] px-1 ${r.starred ? 'text-yellow-400' : 'text-gray-600 hover:text-yellow-500'}`}>
                {r.starred ? '★' : '☆'}
              </button>
              <button onClick={() => regenerate(r.id)} className="text-[10px] text-gray-600 hover:text-indigo-400 px-1" title="Regenerate">↻</button>
              <button onClick={() => del(r.id)} className="text-[10px] text-gray-600 hover:text-red-400 px-1" title="Delete">✕</button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
