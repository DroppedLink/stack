import { useState, useMemo } from 'react';
import { ModelInfo, ModelType } from '../types';

const statusDot: Record<string, string> = {
  running: 'bg-emerald-500 dark:bg-emerald-400',
  loading: 'bg-amber-500 dark:bg-amber-400 animate-pulse',
  error: 'bg-red-500 dark:bg-red-400',
  available: 'bg-gray-400 dark:bg-gray-500',
};

const typeBadge: Record<string, string> = {
  llm: 'bg-blue-500/20 text-blue-700 dark:text-blue-300 border-blue-500/30',
  image_gen: 'bg-purple-500/20 text-purple-700 dark:text-purple-300 border-purple-500/30',
  voice: 'bg-amber-500/20 text-amber-700 dark:text-amber-300 border-amber-500/30',
  multimodal: 'bg-cyan-500/20 text-cyan-700 dark:text-cyan-300 border-cyan-500/30',
};

const typeLabels: Record<string, string> = {
  llm: 'LLM',
  image_gen: 'Image',
  voice: 'Voice',
  multimodal: 'Multi',
};

type FilterTab = 'all' | ModelType;

export function ModelCatalog({
  models,
  onSelect,
  loading = false,
}: {
  models: ModelInfo[];
  onSelect: (model: ModelInfo) => void;
  loading?: boolean;
}) {
  const [filter, setFilter] = useState<FilterTab>('all');
  const [search, setSearch] = useState('');

  const filtered = useMemo(() => models.filter((m) => {
    if (filter !== 'all' && m.type !== filter) return false;
    if (search && !m.name.toLowerCase().includes(search.toLowerCase()) && !m.id.toLowerCase().includes(search.toLowerCase())) return false;
    return true;
  }), [models, filter, search]);

  const tabs: { key: FilterTab; label: string }[] = [
    { key: 'all', label: `All (${models.length})` },
    { key: 'llm', label: `LLM (${models.filter((m) => m.type === 'llm').length})` },
    { key: 'image_gen', label: `Image (${models.filter((m) => m.type === 'image_gen').length})` },
    { key: 'voice', label: `Voice (${models.filter((m) => m.type === 'voice').length})` },
    { key: 'multimodal', label: `Multi (${models.filter((m) => m.type === 'multimodal').length})` },
  ];

  return (
    <div className="space-y-4">
      {/* Search and filter */}
      <div className="flex items-center gap-3">
        <input
          type="text"
          placeholder="Search models..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="flex-1 rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-3 py-2 text-sm text-gray-900 dark:text-gray-100 placeholder-gray-400 dark:placeholder-gray-500 focus:border-blue-500 focus:outline-none"
        />
        <button
          onClick={() => setSearch('')}
          className="text-xs text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300"
        >
          Clear
        </button>
      </div>

      {/* Filter tabs */}
      <div className="flex gap-1 rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-1">
        {tabs.map((tab) => (
          <button
            key={tab.key}
            onClick={() => setFilter(tab.key)}
            className={`rounded px-3 py-1.5 text-xs font-medium transition-colors ${
              filter === tab.key
                ? 'bg-gray-200 dark:bg-gray-700 text-gray-900 dark:text-white'
                : 'text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Model list */}
      <div className="space-y-2">
        {loading ? (
          <>
            {[0, 1, 2, 3, 4].map((i) => (
              <div key={i} className="flex items-center justify-between rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 px-4 py-3 animate-pulse">
                <div className="flex items-center gap-3">
                  <div className="h-2.5 w-2.5 rounded-full bg-gray-300 dark:bg-gray-700" />
                  <div className="space-y-1.5">
                    <div className="h-3.5 w-28 rounded bg-gray-200 dark:bg-gray-700" />
                    <div className="h-2.5 w-20 rounded bg-gray-200 dark:bg-gray-700" />
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <div className="h-4 w-10 rounded bg-gray-200 dark:bg-gray-700" />
                  <div className="h-3 w-8 rounded bg-gray-200 dark:bg-gray-700" />
                </div>
              </div>
            ))}
          </>
        ) : filtered.map((model) => (
          <button
            key={model.id}
            onClick={() => onSelect(model)}
            className="w-full flex items-center justify-between rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 px-4 py-3 text-left hover:border-gray-300 dark:hover:border-gray-700 transition-colors"
          >
            <div className="flex items-center gap-3">
              <div className={`h-2.5 w-2.5 rounded-full ${statusDot[model.status]}`} />
              <div>
                <div className="font-medium">{model.name}</div>
                <div className="text-xs text-gray-400 dark:text-gray-500">
                  {model.parameters && <span className="mr-2">{model.parameters}</span>}
                  {model.quantization && <span className="mr-2">{model.quantization}</span>}
                  {(model.size_disk / 1024 ** 3).toFixed(1)} GB disk
                </div>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <span className={`rounded px-2 py-0.5 text-xs border ${typeBadge[model.type]}`}>
                {typeLabels[model.type]}
              </span>
              <span className="text-xs text-gray-400 dark:text-gray-500">{(model.estimated_vram / 1024 ** 3).toFixed(1)} GB</span>
              <span className="text-xs text-gray-400 dark:text-gray-600">{model.backend}</span>
            </div>
          </button>
        ))}
        {!loading && filtered.length === 0 && (
          <div className="py-8 text-center text-gray-400 dark:text-gray-500">
            {models.length === 0 ? 'No models discovered. Add models to watched directories.' : 'No models match your filter.'}
          </div>
        )}
      </div>
    </div>
  );
}
