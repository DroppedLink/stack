import { useEffect, useState } from 'react';
import { SystemStatus, ModelInfo, ActivityEntry } from '../types';
import { api } from '../api';

const SERVICES = [
  { id: 'ace-step', name: 'ACE-Step', capability: 'music' },
  { id: 'f5-tts', name: 'F5-TTS', capability: 'tts' },
  { id: 'whisper', name: 'Whisper', capability: 'stt' },
  { id: 'qwen', name: 'Qwen', capability: 'chat' },
] as const;

function relativeTime(ts: string) {
  const diff = (Date.now() - new Date(ts).getTime()) / 1000;
  if (diff < 60) return 'just now';
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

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
  const [activities, setActivities] = useState<ActivityEntry[]>([]);
  const [scanning, setScanning] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const fetchActivities = () => {
      api.getActivities({ limit: 5 }).then((a) => { if (!cancelled) setActivities(a); }).catch(() => {});
    };
    fetchActivities();
    const id = setInterval(fetchActivities, 30000);
    return () => { cancelled = true; clearInterval(id); };
  }, []);

  const serviceState = (svc: (typeof SERVICES)[number]) => {
    const match = models.find(
      (m) => m.id.toLowerCase().includes(svc.id) || m.capabilities?.some((c) => c === svc.capability)
    );
    if (!match) return { status: 'stopped' as const, modelId: null as string | null };
    if (match.status === 'running') return { status: 'running' as const, modelId: match.id };
    if (match.status === 'loading') return { status: 'loading' as const, modelId: match.id };
    if (match.status === 'error') return { status: 'error' as const, modelId: match.id };
    return { status: 'stopped' as const, modelId: match.id };
  };

  const handleScan = async () => { setScanning(true); try { await api.triggerScan(); } finally { setScanning(false); } };
  const handleStartAll = () => models.filter((m) => m.status === 'available').forEach((m) => onStart(m.id));
  const handleStopAll = () => models.filter((m) => m.status === 'running').forEach((m) => onStop(m.id));

  const mem = status?.memory;
  const memUsedPct = mem ? ((mem.total_gb - mem.available_gb) / mem.total_gb) * 100 : 0;
  const caps = status?.capabilities;

  const badgeLit = (cap: string) => {
    if (!caps) return false;
    const map: Record<string, boolean> = {
      chat: caps.chat_completion,
      voice: caps.voice_cloning,
      music: caps.image_generation,
      stt: caps.speech_to_text,
      tts: caps.text_to_speech,
    };
    return map[cap] ?? false;
  };

  if (!status) return <div className="p-8 text-gray-400 dark:text-gray-500">Connecting...</div>;

  return (
    <div className="space-y-5">
      {/* Service Health Cards */}
      <div className="grid grid-cols-4 gap-3">
        {SERVICES.map((svc) => {
          const { status: s, modelId } = serviceState(svc);
          const dotColor = s === 'running' ? 'bg-emerald-500 dark:bg-emerald-400'
            : s === 'loading' ? 'bg-amber-500 dark:bg-amber-400 animate-pulse'
            : s === 'error' ? 'bg-red-500 dark:bg-red-400' : 'bg-gray-400 dark:bg-gray-600';
          const label = s === 'running' ? 'Running' : s === 'loading' ? 'Loading...' : s === 'error' ? 'Error' : 'Stopped';
          const isClickable = modelId && s !== 'loading';
          return (
            <button key={svc.id} onClick={() => modelId && (s === 'running' ? onStop(modelId) : onStart(modelId))}
              className="flex flex-col items-center gap-2 rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4 hover:border-blue-500/40 transition-colors disabled:opacity-40"
              disabled={!isClickable}>
              <span className="text-sm font-semibold">{svc.name}</span>
              <div className={`h-2.5 w-2.5 rounded-full ${dotColor}`} />
              <span className="text-xs text-gray-500 dark:text-gray-400">{label}</span>
            </button>
          );
        })}
      </div>

      {/* System Resources + Quick Actions */}
      <div className="grid grid-cols-5 gap-4">
        {/* Resources */}
        <div className="col-span-3 rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4">
          <div className="mb-2 flex items-center justify-between text-xs text-gray-500 dark:text-gray-400">
            <span>Memory</span>
            <span>{(mem?.available_gb ?? 0).toFixed(1)} GB available / {(mem?.total_gb ?? 0).toFixed(1)} GB total</span>
          </div>
          <div className="h-6 w-full overflow-hidden rounded bg-gray-200 dark:bg-gray-800">
            <div className="h-full rounded bg-blue-600/80 dark:bg-blue-500/70 transition-all" style={{ width: `${Math.min(memUsedPct, 100)}%` }} />
          </div>
          <div className="mt-1 flex justify-between text-[11px] text-gray-400 dark:text-gray-500">
            <span>{(mem?.used_by_models_gb ?? 0).toFixed(1)} GB used</span>
            <span>{(mem?.system_reserved_gb ?? 0).toFixed(1)} GB reserved</span>
          </div>
        </div>

        {/* Quick Actions */}
        <div className="col-span-2 rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4 flex flex-col gap-2">
          <span className="text-xs text-gray-500 dark:text-gray-400 uppercase tracking-wide font-medium mb-1">Quick Actions</span>
          <div className="flex gap-2">
            <button onClick={handleStartAll}
              className="flex-1 rounded px-3 py-1.5 text-sm font-medium bg-emerald-600/15 text-emerald-700 dark:text-emerald-400 hover:bg-emerald-600/25 transition-colors">
              Start All
            </button>
            <button onClick={handleStopAll}
              className="flex-1 rounded px-3 py-1.5 text-sm font-medium bg-red-600/15 text-red-700 dark:text-red-400 hover:bg-red-600/25 transition-colors">
              Stop All
            </button>
          </div>
          <button onClick={handleScan} disabled={scanning}
            className="rounded px-3 py-1.5 text-sm font-medium bg-blue-600/15 text-blue-700 dark:text-blue-400 hover:bg-blue-600/25 transition-colors disabled:opacity-50">
            {scanning ? 'Scanning...' : 'Scan Models'}
          </button>
        </div>
      </div>

      {/* Recent Activity + Capabilities */}
      <div className="grid grid-cols-5 gap-4">
        {/* Activity */}
        <div className="col-span-3 rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4">
          <h3 className="mb-3 text-xs text-gray-500 dark:text-gray-400 uppercase tracking-wide font-medium">Recent Activity</h3>
          {activities.length === 0 ? (
            <p className="text-sm text-gray-400 dark:text-gray-600">No recent activity</p>
          ) : (
            <div className="space-y-2">
              {activities.map((a) => {
                const dot = a.status === 'success' ? 'bg-emerald-500 dark:bg-emerald-400'
                  : a.status === 'error' ? 'bg-red-500 dark:bg-red-400' : 'bg-gray-400 dark:bg-gray-600';
                return (
                  <div key={a.id} className="flex items-center gap-2 text-sm">
                    <div className={`h-1.5 w-1.5 shrink-0 rounded-full ${dot}`} />
                    <span className="truncate text-gray-700 dark:text-gray-300">{a.title}</span>
                    <span className="ml-auto shrink-0 text-xs text-gray-400 dark:text-gray-600">{relativeTime(a.timestamp)}</span>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Capabilities */}
        <div className="col-span-2 rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4">
          <h3 className="mb-3 text-xs text-gray-500 dark:text-gray-400 uppercase tracking-wide font-medium">Capabilities</h3>
          <div className="flex flex-wrap gap-2">
            {(['Chat', 'Voice', 'Music', 'STT', 'TTS'] as const).map((cap) => {
              const lit = badgeLit(cap.toLowerCase());
              return (
                <span key={cap}
                  className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                    lit
                      ? 'border-blue-500/40 bg-blue-500/15 text-blue-700 dark:text-blue-300'
                      : 'border-gray-200 dark:border-gray-700 bg-gray-100 dark:bg-gray-800 text-gray-400 dark:text-gray-600'
                  }`}>
                  {cap}
                </span>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
