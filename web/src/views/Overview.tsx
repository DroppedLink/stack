import { SystemStatus, ModelInfo } from '../types';

function formatBytes(gb: number) {
  return `${gb.toFixed(1)} GB`;
}

function formatUptime(seconds: number) {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

const statusDot: Record<string, string> = {
  running: 'bg-emerald-500 dark:bg-emerald-400',
  loading: 'bg-amber-500 dark:bg-amber-400 animate-pulse',
  error: 'bg-red-500 dark:bg-red-400',
  available: 'bg-gray-400 dark:bg-gray-500',
};

const typeColor: Record<string, string> = {
  llm: 'bg-blue-500/20 text-blue-700 dark:text-blue-300 border-blue-500/30',
  image_gen: 'bg-purple-500/20 text-purple-700 dark:text-purple-300 border-purple-500/30',
  voice: 'bg-amber-500/20 text-amber-700 dark:text-amber-300 border-amber-500/30',
  multimodal: 'bg-cyan-500/20 text-cyan-700 dark:text-cyan-300 border-cyan-500/30',
};

export function Overview({
  status,
  models,
  onStart,
  onStop,
}: {
  status: SystemStatus | null;
  models: ModelInfo[];
  onStart: (id: string) => void;
  onStop: (id: string) => void;
}) {
  if (!status) {
    return <div className="p-8 text-gray-400 dark:text-gray-500">Connecting...</div>;
  }

  const { memory, running_models, capabilities } = status;
  const usedPercent = ((memory.used_by_models_gb + memory.system_reserved_gb) / memory.total_gb) * 100;

  const running = models.filter((m) => m.status === 'running');
  const available = models.filter((m) => m.status === 'available');

  return (
    <div className="space-y-6">
      {/* Stats bar */}
      <div className="grid grid-cols-4 gap-4">
        <StatCard label="Available Memory" value={formatBytes(memory.available_gb)} sub={`of ${formatBytes(memory.total_gb)}`} />
        <StatCard label="Running Models" value={String(running.length)} sub={`of ${models.length} total`} />
        <StatCard label="Memory in Use" value={formatBytes(memory.used_by_models_gb)} sub={`Usable pool: ${formatBytes(memory.usable_pool_gb)}`} />
        <StatCard label="Capabilities" value={Object.values(capabilities).filter(Boolean).length.toString()} sub="active services" />
      </div>

      {/* Memory pool bar */}
      <div className="rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4">
        <div className="mb-2 flex items-center justify-between text-sm">
          <span className="text-gray-600 dark:text-gray-400">Memory Pool ({formatBytes(memory.total_gb)})</span>
          <span className="text-gray-400 dark:text-gray-500">{usedPercent.toFixed(0)}% used</span>
        </div>
        <div className="h-8 w-full overflow-hidden rounded bg-gray-200 dark:bg-gray-800">
          <div className="flex h-full">
            {running_models.map((m) => {
              const pct = (m.memory_used_gb / memory.total_gb) * 100;
              return (
                <div
                  key={m.id}
                  className="flex items-center justify-center text-xs font-medium text-white bg-blue-600/80 border-r border-white/50 dark:border-gray-900/50"
                  style={{ width: `${pct}%` }}
                  title={`${m.id}: ${formatBytes(m.memory_used_gb)}`}
                >
                  {pct > 8 && m.id.slice(0, 12)}
                </div>
              );
            })}
            <div
              className="bg-gray-300 dark:bg-gray-700/50 border-r border-white/50 dark:border-gray-900/50"
              style={{ width: `${(memory.system_reserved_gb / memory.total_gb) * 100}%` }}
              title={`System reserved: ${formatBytes(memory.system_reserved_gb)}`}
            />
          </div>
        </div>
      </div>

      {/* Active endpoints */}
      {running_models.length > 0 && (
        <div className="rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4">
          <h3 className="mb-3 text-sm font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wide">Active Endpoints</h3>
          <div className="space-y-2">
            {running_models.map((m) => (
              <div key={m.id} className="flex items-center justify-between rounded bg-gray-100 dark:bg-gray-800/50 px-3 py-2">
                <div className="flex items-center gap-3">
                  <div className={`h-2 w-2 rounded-full ${statusDot.running}`} />
                  <span className="font-medium">{m.id}</span>
                  <span className={`rounded px-1.5 py-0.5 text-xs border ${typeColor[m.type] || ''}`}>{m.type}</span>
                </div>
                <div className="flex items-center gap-4 text-sm text-gray-500 dark:text-gray-400">
                  <span>{formatUptime(m.uptime_seconds)}</span>
                  <span>{m.requests_served} reqs</span>
                  <span className="font-mono text-blue-600 dark:text-blue-400">{m.endpoint}</span>
                  <button
                    onClick={() => onStop(m.id)}
                    className="rounded px-2 py-1 text-xs bg-red-500/10 text-red-600 dark:text-red-400 hover:bg-red-500/20 transition-colors"
                  >
                    Stop
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Quick start */}
      {available.length > 0 && (
        <div className="rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4">
          <h3 className="mb-3 text-sm font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wide">Quick Start</h3>
          <div className="flex flex-wrap gap-2">
            {available.map((m) => (
              <button
                key={m.id}
                onClick={() => onStart(m.id)}
                className="flex items-center gap-2 rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-3 py-2 text-sm hover:border-blue-500/50 dark:hover:bg-gray-800/80 transition-colors"
              >
                <div className={`h-2 w-2 rounded-full ${statusDot[m.status]}`} />
                <span>{m.name}</span>
                <span className="text-gray-400 dark:text-gray-500">{(m.estimated_vram / 1024 ** 3).toFixed(1)} GB</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function StatCard({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div className="rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4">
      <div className="text-xs text-gray-400 dark:text-gray-500 uppercase tracking-wide">{label}</div>
      <div className="mt-1 text-2xl font-semibold">{value}</div>
      <div className="text-xs text-gray-400 dark:text-gray-500">{sub}</div>
    </div>
  );
}
