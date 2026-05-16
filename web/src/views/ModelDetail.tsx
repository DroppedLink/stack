import { useState, useEffect, useRef } from 'react';
import { ModelInfo, VllmStats, RequestLogEntry } from '../types';
import { api } from '../api';

const statusLabel: Record<string, string> = {
  running: 'Running',
  loading: 'Loading',
  error: 'Error',
  available: 'Available',
};

const statusColor: Record<string, string> = {
  running: 'text-emerald-600 dark:text-emerald-400',
  loading: 'text-amber-600 dark:text-amber-400',
  error: 'text-red-600 dark:text-red-400',
  available: 'text-gray-400',
};

export function ModelDetail({
  model,
  onBack,
  onRefresh,
}: {
  model: ModelInfo;
  onBack: () => void;
  onRefresh: () => void;
}) {
  const isRunning = model.status === 'running';
  const isLoading = model.status === 'loading';
  const isLlm = model.type === 'llm';

  const [vllmStats, setVllmStats] = useState<VllmStats | null>(null);
  const [requestLog, setRequestLog] = useState<RequestLogEntry[]>([]);
  const prevStatsRef = useRef<VllmStats | null>(null);
  const [tokensPerSec, setTokensPerSec] = useState<number>(0);

  async function handleStart() {
    try {
      await api.startModel(model.id);
      onRefresh();
    } catch (e: any) {
      alert(e?.detail?.message || e?.detail || 'Failed to start model');
      onRefresh();
    }
  }

  async function handleStop() {
    try {
      await api.stopModel(model.id);
      onRefresh();
    } catch {
      onRefresh();
    }
  }

  async function handleRestart() {
    try {
      await api.restartModel(model.id);
      onRefresh();
    } catch {
      onRefresh();
    }
  }

  async function handleEvaluate() {
    try {
      const result = await api.evaluate(model.id);
      if (result.feasible) {
        alert(`Feasible! Requires ${result.required_memory_gb.toFixed(1)} GB, ${result.available_memory_gb.toFixed(1)} GB available.`);
      } else {
        const lines = [`Not feasible: needs ${result.required_memory_gb.toFixed(1)} GB, only ${result.available_memory_gb.toFixed(1)} GB free.`];
        if (result.conflicts.length > 0) {
          lines.push('\nStop these to make room:');
          result.conflicts.forEach((c) => lines.push(`  - ${c.model_id} (${c.memory_reclaim_gb.toFixed(1)} GB, priority ${c.priority})`));
        }
        if (result.alternatives.length > 0) {
          lines.push('\nAlternatives that fit:');
          result.alternatives.forEach((a) => lines.push(`  - ${a.model_id} (${a.required_memory_gb.toFixed(1)} GB) - ${a.note}`));
        }
        alert(lines.join('\n'));
      }
    } catch {
      alert('Failed to evaluate');
    }
  }

  useEffect(() => {
    if (!isRunning || !isLlm) return;

    let cancelled = false;
    const poll = async () => {
      if (cancelled) return;
      try {
        const [stats, log] = await Promise.all([
          api.getVllmStats(model.id),
          api.getRequestLog(model.id),
        ]);
        if (cancelled) return;
        if (stats) {
          const prev = prevStatsRef.current;
          if (prev && prev.generation_tokens_total > 0) {
            const elapsed = stats.fetched_at - prev.fetched_at;
            if (elapsed > 0) {
              setTokensPerSec((stats.generation_tokens_total - prev.generation_tokens_total) / elapsed);
            }
          }
          prevStatsRef.current = stats;
          setVllmStats(stats);
        }
        setRequestLog(log);
      } catch { /* ignore */ }
    };
    poll();
    const interval = setInterval(poll, 4000);
    return () => { cancelled = true; clearInterval(interval); };
  }, [isRunning, isLlm, model.id]);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <button onClick={onBack} className="text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300 transition-colors">
            &larr; Back
          </button>
          <h2 className="text-xl font-semibold">{model.name}</h2>
          <span className={`text-sm font-medium ${statusColor[model.status]}`}>
            {statusLabel[model.status]}
          </span>
        </div>
        <div className="flex gap-2">
          {!isRunning && !isLoading && (
            <>
              <button onClick={handleEvaluate} className="rounded px-3 py-1.5 text-sm bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 hover:border-gray-300 dark:hover:border-gray-600 transition-colors">
                Evaluate
              </button>
              <button onClick={handleStart} className="rounded px-3 py-1.5 text-sm bg-blue-600 hover:bg-blue-500 transition-colors">
                Start
              </button>
            </>
          )}
          {isRunning && (
            <>
              <button onClick={handleRestart} className="rounded px-3 py-1.5 text-sm bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 hover:border-gray-300 dark:hover:border-gray-600 transition-colors">
                Restart
              </button>
              <button onClick={handleStop} className="rounded px-3 py-1.5 text-sm bg-red-600/80 hover:bg-red-500 transition-colors">
                Stop
              </button>
            </>
          )}
        </div>
      </div>

      {/* Details grid */}
      <div className="grid grid-cols-2 gap-4">
        <DetailRow label="ID" value={model.id} />
        <DetailRow label="Type" value={model.type} />
        <DetailRow label="Backend" value={model.backend} />
        <DetailRow label="Parameters" value={model.parameters || 'Unknown'} />
        <DetailRow label="Quantization" value={model.quantization || 'Unknown'} />
        <DetailRow label="Priority" value={String(model.priority)} />
        <DetailRow label="Disk Size" value={`${(model.size_disk / 1024 ** 3).toFixed(1)} GB`} />
        <DetailRow label="Est. VRAM" value={`${(model.estimated_vram / 1024 ** 3).toFixed(1)} GB`} />
        {isRunning && model.endpoint && <DetailRow label="Endpoint" value={model.endpoint} monospace />}
        <DetailRow label="Path" value={model.path} monospace />
        <div className="col-span-2">
          <span className="text-xs text-gray-400 dark:text-gray-500 uppercase tracking-wide">Capabilities</span>
          <div className="mt-1 flex flex-wrap gap-1">
            {model.capabilities.map((c) => (
              <span key={c} className="rounded bg-gray-100 dark:bg-gray-800 px-2 py-0.5 text-xs text-gray-700 dark:text-gray-300">{c}</span>
            ))}
            {model.capabilities.length === 0 && <span className="text-sm text-gray-400 dark:text-gray-500">None listed</span>}
          </div>
        </div>
      </div>

      {/* vLLM Live Stats */}
      {isRunning && isLlm && (
        <div className="rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4">
          <h3 className="mb-3 text-sm font-medium text-gray-400 uppercase tracking-wide">vLLM Live Stats</h3>
          {vllmStats ? (
            <div className="space-y-4">
              <div className="grid grid-cols-4 gap-3">
                <StatCard label="Running" value={String(vllmStats.requests_running)} color="text-emerald-400" />
                <StatCard label="Queued" value={String(vllmStats.requests_waiting)} color="text-amber-400" />
                <StatCard label="Completed" value={formatNumber(vllmStats.requests_completed_total)} />
                <StatCard label="Preempted" value={String(vllmStats.requests_preempted)} color={vllmStats.requests_preempted > 0 ? 'text-red-400' : undefined} />
              </div>
              <div className="grid grid-cols-4 gap-3">
                <StatCard label="Prompt Tokens" value={formatNumber(vllmStats.prompt_tokens_total)} />
                <StatCard label="Gen Tokens" value={formatNumber(vllmStats.generation_tokens_total)} />
                <StatCard label="Tokens/sec" value={tokensPerSec.toFixed(1)} color="text-blue-400" />
                <StatCard label="GPU Memory" value={formatBytes(vllmStats.gpu_memory_bytes)} />
              </div>
              <div className="grid grid-cols-3 gap-3">
                <StatCard label="KV Cache" value={`${vllmStats.kv_cache_usage_percent.toFixed(1)}%`} color={kvCacheColor(vllmStats.kv_cache_usage_percent)} />
                <StatCard label="Avg TTFT" value={formatSeconds(vllmStats.avg_ttft_seconds)} />
                <StatCard label="Avg E2E" value={formatSeconds(vllmStats.avg_e2e_seconds)} />
              </div>
              {/* KV cache bar */}
              <div className="h-2 w-full overflow-hidden rounded bg-gray-800">
                <div
                  className="h-full rounded transition-all duration-500"
                  style={{
                    width: `${Math.min(vllmStats.kv_cache_usage_percent, 100)}%`,
                    backgroundColor: kvCacheBarColor(vllmStats.kv_cache_usage_percent),
                  }}
                />
              </div>
            </div>
          ) : (
            <p className="text-sm text-gray-400 dark:text-gray-500">Waiting for vLLM metrics...</p>
          )}
        </div>
      )}

      {/* Request Log */}
      {isRunning && isLlm && (
        <div className="rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4">
          <h3 className="mb-3 text-sm font-medium text-gray-400 uppercase tracking-wide">
            Request Log
            {requestLog.length > 0 && (
              <span className="ml-2 text-gray-600 normal-case tracking-normal">({requestLog.length})</span>
            )}
          </h3>
          {requestLog.length === 0 ? (
            <p className="text-sm text-gray-400 dark:text-gray-500">No requests recorded yet.</p>
          ) : (
            <div className="max-h-96 overflow-y-auto">
              <table className="w-full text-xs">
                <thead className="sticky top-0 bg-gray-900">
                  <tr className="border-b border-gray-200 dark:border-gray-800 text-left text-gray-400 dark:text-gray-500">
                    <th className="pb-2 pr-3 font-medium">Time</th>
                    <th className="pb-2 pr-3 font-medium">Mode</th>
                    <th className="pb-2 pr-3 font-medium">Prompt</th>
                    <th className="pb-2 pr-3 font-medium">Response</th>
                    <th className="pb-2 pr-3 font-medium">Tokens</th>
                    <th className="pb-2 pr-3 font-medium">Latency</th>
                    <th className="pb-2 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {requestLog.map((entry, i) => (
                    <tr key={i} className="border-b border-gray-100 dark:border-gray-800/50">
                      <td className="py-1.5 pr-3 text-gray-400 whitespace-nowrap">
                        {new Date(entry.timestamp * 1000).toLocaleTimeString()}
                      </td>
                      <td className="py-1.5 pr-3">
                        <ModeBadge mode={entry.mode} />
                      </td>
                      <td className="py-1.5 pr-3 text-gray-300 max-w-[200px] truncate">
                        {entry.prompt_preview || '-'}
                      </td>
                      <td className="py-1.5 pr-3 text-gray-400 max-w-[200px] truncate italic">
                        {entry.response_preview || '-'}
                      </td>
                      <td className="py-1.5 pr-3 text-gray-400 whitespace-nowrap">
                        {entry.prompt_tokens > 0
                          ? `${entry.prompt_tokens}/${entry.completion_tokens}`
                          : '-'}
                      </td>
                      <td className="py-1.5 pr-3 text-gray-400 whitespace-nowrap">
                        {entry.latency_ms > 0 ? `${Math.round(entry.latency_ms)}ms` : '-'}
                      </td>
                      <td className="py-1.5">
                        <span className={`inline-block h-2 w-2 rounded-full ${entry.status === 'success' ? 'bg-emerald-400' : 'bg-red-400'}`} title={entry.error_message || entry.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function DetailRow({ label, value, monospace }: { label: string; value: string; monospace?: boolean }) {
  return (
    <div>
      <span className="text-xs text-gray-400 dark:text-gray-500 uppercase tracking-wide">{label}</span>
      <div className={`mt-0.5 text-sm ${monospace ? 'font-mono text-gray-400' : ''}`}>{value}</div>
    </div>
  );
}

function StatCard({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <div className="rounded bg-gray-100 dark:bg-gray-800/50 px-3 py-2">
      <div className="text-[10px] text-gray-500 uppercase tracking-wide">{label}</div>
      <div className={`mt-0.5 text-lg font-semibold ${color || 'text-gray-200'}`}>{value}</div>
    </div>
  );
}

function ModeBadge({ mode }: { mode: string }) {
  const styles: Record<string, string> = {
    thinking: 'bg-blue-500/20 text-blue-300 border-blue-500/30',
    fast: 'bg-amber-500/20 text-amber-300 border-amber-500/30',
    direct: 'bg-gray-500/20 text-gray-300 border-gray-500/30',
  };
  return (
    <span className={`rounded border px-1.5 py-0.5 text-[10px] ${styles[mode] || styles.direct}`}>
      {mode}
    </span>
  );
}

function formatNumber(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(n);
}

function formatBytes(bytes: number): string {
  if (bytes === 0) return '0 GB';
  return `${(bytes / (1024 ** 3)).toFixed(1)} GB`;
}

function formatSeconds(s: number): string {
  if (s === 0) return '-';
  if (s < 1) return `${(s * 1000).toFixed(0)}ms`;
  return `${s.toFixed(2)}s`;
}

function kvCacheColor(pct: number): string {
  if (pct > 90) return 'text-red-400';
  if (pct > 70) return 'text-amber-400';
  return 'text-emerald-400';
}

function kvCacheBarColor(pct: number): string {
  if (pct > 90) return '#f87171';
  if (pct > 70) return '#fbbf24';
  return '#34d399';
}
