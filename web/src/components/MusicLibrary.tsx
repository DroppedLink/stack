import { useState, useEffect, useRef } from 'react';
import type { MusicGeneration, MusicSample } from '../types';
import { api } from '../api';
import { useToast } from './Toast';

type Tab = 'generations' | 'samples';

export function MusicLibrary() {
  const [tab, setTab] = useState<Tab>('generations');
  const [generations, setGenerations] = useState<MusicGeneration[]>([]);
  const [samples, setSamples] = useState<MusicSample[]>([]);
  const [filter, setFilter] = useState<'all' | 'starred'>('all');
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const [confirmDeleteSample, setConfirmDeleteSample] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [genreFilter, setGenreFilter] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);
  const { addToast } = useToast();

  useEffect(() => {
    reload();
  }, []);

  // Debounced search
  useEffect(() => {
    if (tab !== 'generations') return;
    const timer = setTimeout(() => {
      reload(searchQuery, genreFilter);
    }, 300);
    return () => clearTimeout(timer);
  }, [searchQuery, genreFilter, tab, filter]);

  async function reload(search?: string, genre?: string) {
    const [gens, samps] = await Promise.all([
      api.listMusicHistory({ search: search || undefined, genre: genre || undefined, starred: filter === 'starred' ? true : undefined }).catch(() => []),
      api.listMusicSamples().catch(() => []),
    ]);
    setGenerations(gens);
    setSamples(samps);
  }

  async function toggleStar(gen: MusicGeneration) {
    await api.updateMusicHistory(gen.id, { starred: !gen.starred });
    setGenerations((prev) => prev.map((g) => g.id === gen.id ? { ...g, starred: !g.starred } : g));
  }

  async function deleteGen(id: string) {
    await api.deleteMusicHistory(id);
    setGenerations((prev) => prev.filter((g) => g.id !== id));
    setConfirmDelete(null);
  }

  async function downloadAudio(gen: MusicGeneration, format: string = 'mp3') {
    try {
      const { blob } = await api.getMusicGenerationAudio(gen.id, format);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${gen.config.title || gen.id}.${format}`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (e) {
      console.error('Download failed:', e);
      addToast('Download failed. Please try again.', 'error');
    }
  }

  async function uploadSample(files: FileList | null) {
    if (!files?.length) return;
    const fd = new FormData();
    fd.append('name', files[0].name.replace(/\.[^.]+$/, ''));
    fd.append('audio', files[0]);
    await api.uploadMusicSample(fd);
    await reload();
  }

  async function deleteSample(id: string) {
    await api.deleteMusicSample(id);
    setSamples((prev) => prev.filter((s) => s.id !== id));
    setConfirmDeleteSample(null);
  }

  const filtered = filter === 'starred' ? generations.filter((g) => g.starred) : generations;
  const completed = filtered.filter((g) => g.status === 'completed');

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-gray-200 dark:border-gray-800 px-4 py-2">
        <div className="flex items-center gap-3">
          <div className="flex rounded-lg border border-gray-200 dark:border-gray-800 overflow-hidden">
            <button
              onClick={() => setTab('generations')}
              className={`px-3 py-1 text-xs transition-colors ${tab === 'generations' ? 'bg-gray-100 dark:bg-gray-800 text-violet-700 dark:text-violet-300' : 'text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200'}`}
            >
              Generations ({generations.filter((g) => g.status === 'completed').length})
            </button>
            <button
              onClick={() => setTab('samples')}
              className={`px-3 py-1 text-xs transition-colors ${tab === 'samples' ? 'bg-gray-100 dark:bg-gray-800 text-violet-700 dark:text-violet-300' : 'text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200'}`}
            >
              Samples ({samples.length})
            </button>
          </div>
        </div>
        {tab === 'generations' && (
          <div className="flex items-center gap-2">
            <button
              onClick={() => setFilter('all')}
              className={`px-2 py-0.5 text-xs rounded ${filter === 'all' ? 'text-violet-700 dark:text-violet-300' : 'text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300'}`}
            >
              All
            </button>
            <button
              onClick={() => setFilter('starred')}
              className={`px-2 py-0.5 text-xs rounded ${filter === 'starred' ? 'text-violet-700 dark:text-violet-300' : 'text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300'}`}
            >
              Starred
            </button>
          </div>
        )}
        {tab === 'generations' && (
          <div className="flex items-center gap-2 ml-auto">
            <input
              type="text"
              placeholder="Search..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-32 rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-2 py-1 text-xs text-gray-900 dark:text-gray-300 focus:border-violet-500 focus:outline-none placeholder-gray-400 dark:placeholder-gray-500"
            />
            <select
              value={genreFilter}
              onChange={(e) => setGenreFilter(e.target.value)}
              className="rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-2 py-1 text-xs text-gray-900 dark:text-gray-300 focus:border-violet-500 focus:outline-none"
            >
              <option value="">All Genres</option>
              {Array.from(new Set(generations.map(g => g.config.genre).filter(Boolean))).sort().map(genre => (
                <option key={genre} value={genre}>{genre}</option>
              ))}
            </select>
          </div>
        )}
        {tab === 'samples' && (
          <button
            onClick={() => fileRef.current?.click()}
            className="rounded bg-violet-600 px-3 py-1 text-xs text-white hover:bg-violet-500 transition-colors"
          >
            Upload Sample
          </button>
        )}
        <input
          ref={fileRef}
          type="file"
          accept="audio/*"
          className="hidden"
          onChange={(e) => uploadSample(e.target.files)}
        />
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto p-3 space-y-2">
        {tab === 'generations' ? (
          completed.length === 0 ? (
            <div className="flex h-full items-center justify-center">
              <p className="text-xs text-gray-400 dark:text-gray-600">No completed generations yet</p>
            </div>
          ) : (
            completed.map((gen) => (
              <div key={gen.id} className="rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-3 space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <h3 className="text-sm font-medium truncate">{gen.config.title || 'Untitled'}</h3>
                    <div className="flex flex-wrap gap-x-3 gap-y-0.5 mt-0.5 text-[11px] text-gray-400 dark:text-gray-500">
                      {gen.config.genre && <span>{gen.config.genre}{gen.config.sub_style ? ` — ${gen.config.sub_style}` : ''}</span>}
                      {gen.config.mood && <span>{gen.config.mood}</span>}
                      <span>{gen.config.duration}s</span>
                      {gen.config.instrumental && <span>Instrumental</span>}
                    </div>
                  </div>
                  <span className="text-[10px] text-gray-400 dark:text-gray-600 whitespace-nowrap">{formatDate(gen.created_at)}</span>
                </div>

                {gen.audio_path && (
                  <>
                    <audio controls className="h-7 w-full" preload="none">
                      <source src={`/api/v1/music/generate/${gen.id}/audio`} type="audio/mpeg" />
                    </audio>
                    <img
                      src={`/api/v1/music/generate/${gen.id}/waveform`}
                      alt="Waveform"
                      className="h-10 w-full rounded"
                      onError={(e) => { (e.target as HTMLImageElement).style.display = 'none'; }}
                    />
                  </>
                )}

                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() => toggleStar(gen)}
                    className={`rounded px-2 py-1 text-xs transition-colors ${gen.starred ? 'text-yellow-500 dark:text-yellow-400 hover:text-yellow-600 dark:hover:text-yellow-300' : 'text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300'}`}
                  >
                    {gen.starred ? '★' : '☆'}
                  </button>
                  <div className="relative group">
                    <button
                      onClick={() => downloadAudio(gen)}
                      className="rounded px-2 py-1 text-xs text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
                    >
                      Download
                    </button>
                    <div className="absolute left-0 top-full mt-1 hidden group-hover:flex flex-col rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 shadow-lg z-10 py-1 min-w-[80px]">
                      {(['mp3', 'wav', 'ogg', 'flac'] as const).map(fmt => (
                        <button
                          key={fmt}
                          onClick={(e) => { e.stopPropagation(); downloadAudio(gen, fmt); }}
                          className="px-3 py-1 text-xs text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700 text-left"
                        >
                          .{fmt.toUpperCase()}
                        </button>
                      ))}
                    </div>
                  </div>
                  {confirmDelete === gen.id ? (
                    <div className="ml-auto flex gap-1">
                      <button onClick={() => deleteGen(gen.id)} className="rounded bg-red-100 dark:bg-red-900/60 px-2 py-1 text-xs text-red-700 dark:text-red-300 hover:bg-red-200 dark:hover:bg-red-900">Delete</button>
                      <button onClick={() => setConfirmDelete(null)} className="rounded px-2 py-1 text-xs text-gray-500 dark:text-gray-400">Cancel</button>
                    </div>
                  ) : (
                    <button onClick={() => setConfirmDelete(gen.id)} className="ml-auto rounded px-2 py-1 text-xs text-gray-400 dark:text-gray-500 hover:text-red-600 dark:hover:text-red-400 transition-colors">
                      Delete
                    </button>
                  )}
                </div>
              </div>
            ))
          )
        ) : (
          samples.length === 0 ? (
            <div className="flex h-full items-center justify-center">
              <p className="text-xs text-gray-400 dark:text-gray-600">No samples uploaded yet</p>
            </div>
          ) : (
            samples.map((s) => (
              <div key={s.id} className="rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-3 space-y-2">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-medium truncate">{s.name}</h3>
                  <span className="text-[10px] text-gray-400 dark:text-gray-600">{formatDate(s.created_at)}</span>
                </div>
                <audio controls className="h-7 w-full" preload="none">
                  <source src={`/api/v1/music/samples/${s.id}/audio`} type="audio/mpeg" />
                </audio>
                <div className="flex items-center">
                  {confirmDeleteSample === s.id ? (
                    <div className="ml-auto flex gap-1">
                      <button onClick={() => deleteSample(s.id)} className="rounded bg-red-100 dark:bg-red-900/60 px-2 py-1 text-xs text-red-700 dark:text-red-300 hover:bg-red-200 dark:hover:bg-red-900">Delete</button>
                      <button onClick={() => setConfirmDeleteSample(null)} className="rounded px-2 py-1 text-xs text-gray-500 dark:text-gray-400">Cancel</button>
                    </div>
                  ) : (
                    <button onClick={() => setConfirmDeleteSample(s.id)} className="ml-auto rounded px-2 py-1 text-xs text-gray-400 dark:text-gray-500 hover:text-red-600 dark:hover:text-red-400 transition-colors">
                      Delete
                    </button>
                  )}
                </div>
              </div>
            ))
          )
        )}
      </div>
    </div>
  );
}

function formatDate(iso: string): string {
  try {
    const d = new Date(iso);
    const now = new Date();
    const diffMs = now.getTime() - d.getTime();
    const diffMin = Math.floor(diffMs / 60000);
    if (diffMin < 1) return 'just now';
    if (diffMin < 60) return `${diffMin}m ago`;
    const diffHr = Math.floor(diffMin / 60);
    if (diffHr < 24) return `${diffHr}h ago`;
    const diffDay = Math.floor(diffHr / 24);
    if (diffDay < 7) return `${diffDay}d ago`;
    return d.toLocaleDateString();
  } catch {
    return '';
  }
}
