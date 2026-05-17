import { useState, useEffect, useCallback } from 'react';
import { api } from '../api';
import { ActivityEntry } from '../types';

function relativeTime(dateStr: string): string {
  const seconds = Math.floor((Date.now() - new Date(dateStr).getTime()) / 1000);
  if (seconds < 60) return 'just now';
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}

function formatDate(dateStr: string): string {
  const d = new Date(dateStr);
  const today = new Date();
  const yesterday = new Date(today);
  yesterday.setDate(yesterday.getDate() - 1);

  if (d.toDateString() === today.toDateString()) return 'Today';
  if (d.toDateString() === yesterday.toDateString()) return 'Yesterday';
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
}

const typeConfig: Record<string, { icon: string; label: string }> = {
  generation: { icon: '♫', label: 'Generations' },
  service: { icon: '⚙', label: 'Services' },
  voice: { icon: '♪', label: 'Voice' },
  system: { icon: '⚡', label: 'System' },
  chat: { icon: '❖', label: 'Chat' },
};

const statusColors: Record<string, string> = {
  success: 'bg-emerald-400',
  error: 'bg-red-400',
  info: 'bg-sky-400',
};

type FilterType = 'all' | 'generation' | 'service' | 'voice' | 'system';

export function ActivityView() {
  const [activities, setActivities] = useState<ActivityEntry[]>([]);
  const [filter, setFilter] = useState<FilterType>('all');
  const [loading, setLoading] = useState(true);

  const fetchActivities = useCallback(async () => {
    try {
      const params: { limit?: number; offset?: number; type?: string } = { limit: 100 };
      if (filter !== 'all') params.type = filter;
      const data = await api.getActivities(params);
      setActivities(data);
    } catch {
      /* ignore */
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => {
    fetchActivities();
    const interval = setInterval(fetchActivities, 30000);
    return () => clearInterval(interval);
  }, [fetchActivities]);

  // Group activities by date
  const grouped: Record<string, ActivityEntry[]> = {};
  for (const activity of activities) {
    const dateKey = formatDate(activity.timestamp);
    if (!grouped[dateKey]) grouped[dateKey] = [];
    grouped[dateKey].push(activity);
  }

  const filterButtons: { key: FilterType; label: string }[] = [
    { key: 'all', label: 'All' },
    { key: 'generation', label: 'Generations' },
    { key: 'service', label: 'Services' },
    { key: 'voice', label: 'Voice' },
    { key: 'system', label: 'System' },
  ];

  return (
    <div className="mx-auto max-w-3xl">
      <div className="mb-6 flex items-center justify-between">
        <h2 className="text-xl font-semibold text-gray-100">Activity Timeline</h2>
        <button
          onClick={fetchActivities}
          className="rounded px-3 py-1.5 text-xs text-gray-400 hover:text-gray-200 hover:bg-gray-800 transition-colors"
        >
          Refresh
        </button>
      </div>

      {/* Filter buttons */}
      <div className="mb-6 flex gap-2">
        {filterButtons.map((btn) => (
          <button
            key={btn.key}
            onClick={() => { setFilter(btn.key); setLoading(true); }}
            className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
              filter === btn.key
                ? 'bg-violet-600 text-white'
                : 'bg-gray-800 text-gray-400 hover:text-gray-200 hover:bg-gray-700'
            }`}
          >
            {btn.label}
          </button>
        ))}
      </div>

      {/* Timeline */}
      {loading && activities.length === 0 ? (
        <div className="space-y-8">
          <div>
            <div className="mb-3 flex items-center gap-3">
              <div className="h-3 w-16 rounded bg-gray-800 animate-pulse" />
              <div className="h-px flex-1 bg-gray-800" />
            </div>
            <div className="relative ml-3 border-l-2 border-gray-800 pl-6 space-y-1">
              {[0, 1, 2, 3, 4].map((i) => (
                <div key={i} className="rounded-lg p-3 animate-pulse">
                  <div className="flex items-start gap-3">
                    <div className="h-4 w-4 rounded bg-gray-800" />
                    <div className="flex-1 space-y-2">
                      <div className="h-3.5 w-48 rounded bg-gray-800" />
                      <div className="h-2.5 w-32 rounded bg-gray-800" />
                    </div>
                    <div className="h-3 w-12 rounded bg-gray-800" />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      ) : activities.length === 0 ? (
        <div className="py-20 text-center">
          <div className="text-4xl mb-3 text-gray-600">{'⏳'}</div>
          <p className="text-gray-500">No activity yet</p>
          <p className="text-sm text-gray-600 mt-1">Events will appear here as you use Stack</p>
        </div>
      ) : (
        <div className="space-y-8">
          {Object.entries(grouped).map(([dateLabel, items]) => (
            <div key={dateLabel}>
              <div className="mb-3 flex items-center gap-3">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-gray-500">
                  {dateLabel}
                </h3>
                <div className="h-px flex-1 bg-gray-800" />
              </div>
              <div className="relative ml-3 border-l-2 border-gray-800 pl-6 space-y-1">
                {items.map((activity) => {
                  const tc = typeConfig[activity.type] || { icon: '●', label: activity.type };
                  const dotColor = statusColors[activity.status] || statusColors.info;
                  return (
                    <div
                      key={activity.id}
                      className="group relative rounded-lg p-3 hover:bg-gray-800/50 transition-colors"
                    >
                      {/* Timeline dot */}
                      <div className={`absolute -left-[31px] top-4 h-2.5 w-2.5 rounded-full ${dotColor} ring-2 ring-gray-900`} />

                      <div className="flex items-start gap-3">
                        <span className="mt-0.5 text-base leading-none" title={tc.label}>
                          {tc.icon}
                        </span>
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="text-sm font-medium text-gray-200 truncate">
                              {activity.title}
                            </span>
                          </div>
                          {activity.description && (
                            <p className="mt-0.5 text-xs text-gray-500 truncate">
                              {activity.description}
                            </p>
                          )}
                        </div>
                        <span className="shrink-0 text-xs text-gray-600">
                          {relativeTime(activity.timestamp)}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
