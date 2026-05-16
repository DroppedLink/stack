import { useState, useEffect, useCallback } from 'react';
import { api } from '../api';
import { useToast } from '../components/Toast';
import type { ConfigResponse, ConfigMemory, ConfigRegistry, ConfigService, ConfigUpdateRequest } from '../types';

function Card({ title, description, dirty, onSave, children }: {
  title: string;
  description?: string;
  dirty: boolean;
  onSave: () => void;
  children: React.ReactNode;
}) {
  return (
    <div className="rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 shadow-sm">
      <div className="flex items-start justify-between border-b border-gray-100 dark:border-gray-700 px-5 py-4">
        <div>
          <h3 className="text-sm font-semibold text-gray-900 dark:text-white">{title}</h3>
          {description && <p className="mt-0.5 text-xs text-gray-500 dark:text-gray-400">{description}</p>}
        </div>
        <button
          onClick={onSave}
          disabled={!dirty}
          className={`rounded-lg px-3.5 py-1.5 text-xs font-medium transition-colors ${
            dirty
              ? 'bg-blue-600 text-white hover:bg-blue-500 shadow-sm'
              : 'bg-gray-100 dark:bg-gray-700 text-gray-400 dark:text-gray-500 cursor-not-allowed'
          }`}
        >
          Save
        </button>
      </div>
      <div className="px-5 py-4">{children}</div>
    </div>
  );
}

function NumberInput({ label, value, onChange, min, max, step = 1, unit }: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
}) {
  return (
    <div className="flex items-center gap-3">
      <label className="w-44 text-xs font-medium text-gray-600 dark:text-gray-400">{label}</label>
      <input
        type="number"
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        min={min}
        max={max}
        step={step}
        className="w-28 rounded-md border border-gray-200 dark:border-gray-600 bg-white dark:bg-gray-700 px-3 py-1.5 text-sm text-gray-900 dark:text-white focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
      />
      {unit && <span className="text-xs text-gray-400 dark:text-gray-500">{unit}</span>}
    </div>
  );
}

export function SettingsView() {
  const { addToast } = useToast();
  const [loading, setLoading] = useState(true);
  const [config, setConfig] = useState<ConfigResponse | null>(null);

  // Dirty tracking per section
  const [memory, setMemory] = useState<ConfigMemory | null>(null);
  const [registry, setRegistry] = useState<ConfigRegistry | null>(null);
  const [services, setServices] = useState<ConfigService[] | null>(null);

  const [newPath, setNewPath] = useState('');

  const fetchConfig = useCallback(async () => {
    try {
      const cfg = await api.getConfig();
      setConfig(cfg);
      setMemory({ ...cfg.memory });
      setRegistry({ ...cfg.registry, watched_paths: [...cfg.registry.watched_paths] });
      setServices(cfg.builtin_services.map((s) => ({ ...s })));
    } catch (e: any) {
      addToast(e?.detail || 'Failed to load config', 'error');
    } finally {
      setLoading(false);
    }
  }, [addToast]);

  useEffect(() => {
    fetchConfig();
  }, [fetchConfig]);

  const memoryDirty = config !== null && memory !== null && (
    memory.system_reserved_gb !== config.memory.system_reserved_gb ||
    memory.stack_overhead_gb !== config.memory.stack_overhead_gb ||
    memory.scan_interval_s !== config.memory.scan_interval_s
  );

  const registryDirty = config !== null && registry !== null && (
    registry.scan_interval_s !== config.registry.scan_interval_s ||
    JSON.stringify(registry.watched_paths) !== JSON.stringify(config.registry.watched_paths)
  );

  const servicesDirty = config !== null && services !== null && (
    JSON.stringify(services) !== JSON.stringify(config.builtin_services)
  );

  async function saveSection(section: 'memory' | 'registry' | 'builtin_services') {
    const update: ConfigUpdateRequest = {};
    if (section === 'memory' && memory) update.memory = memory;
    if (section === 'registry' && registry) update.registry = registry;
    if (section === 'builtin_services' && services) update.builtin_services = services;

    try {
      const resp = await api.updateConfig(update);
      setConfig(resp.config);
      setMemory({ ...resp.config.memory });
      setRegistry({ ...resp.config.registry, watched_paths: [...resp.config.registry.watched_paths] });
      setServices(resp.config.builtin_services.map((s) => ({ ...s })));
      addToast('Settings saved', 'success');
    } catch (e: any) {
      addToast(e?.detail || 'Failed to save settings', 'error');
    }
  }

  async function handleReload() {
    try {
      const resp = await api.reloadConfig();
      setConfig(resp.config);
      setMemory({ ...resp.config.memory });
      setRegistry({ ...resp.config.registry, watched_paths: [...resp.config.registry.watched_paths] });
      setServices(resp.config.builtin_services.map((s) => ({ ...s })));
      addToast('Config reloaded from disk', 'success');
    } catch (e: any) {
      addToast(e?.detail || 'Failed to reload config', 'error');
    }
  }

  function addRegistryPath() {
    if (!registry || !newPath.trim()) return;
    const trimmed = newPath.trim();
    if (registry.watched_paths.includes(trimmed)) {
      addToast('Path already exists', 'error');
      return;
    }
    setRegistry({ ...registry, watched_paths: [...registry.watched_paths, trimmed] });
    setNewPath('');
  }

  function removeRegistryPath(index: number) {
    if (!registry) return;
    setRegistry({
      ...registry,
      watched_paths: registry.watched_paths.filter((_, i) => i !== index),
    });
  }

  function toggleServiceEnabled(index: number) {
    if (!services) return;
    const updated = [...services];
    updated[index] = { ...updated[index] };
    // Toggle by adding/removing "disabled" from capabilities — we store
    // enabled state by checking if a "__disabled" flag exists in env.
    // Simpler approach: we just track it in the services list and the
    // backend decides what to do. For now, just update priority to 0/restore.
    // Actually, we don't have an "enabled" field on BuiltinService.
    // Let's use a convention: setting estimated_vram_gb to 0 = disabled.
    // But that's hacky. Let's just leave the toggle out since there's no
    // enabled field. We'll show it as a read-only table.
    // Reconsider: the simplest UX is to allow the user to remove/add services.
    // For now, we'll show services as read-only since they're defined in config.yaml.
    void index;
  }

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center">
        <div className="text-sm text-gray-400 dark:text-gray-500">Loading settings...</div>
      </div>
    );
  }

  if (!config || !memory || !registry || !services) {
    return (
      <div className="flex h-full items-center justify-center">
        <div className="text-sm text-red-500">Failed to load configuration</div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div>
        <h2 className="text-lg font-bold text-gray-900 dark:text-white">Settings</h2>
        <p className="text-xs text-gray-500 dark:text-gray-400 mt-0.5">
          Manage memory allocation, model registry paths, and services.
        </p>
      </div>

      {/* Memory Card */}
      <Card
        title="Memory"
        description="Control how GPU memory is allocated and reserved for the system."
        dirty={memoryDirty}
        onSave={() => saveSection('memory')}
      >
        <div className="space-y-3">
          <NumberInput
            label="System Reserved"
            value={memory.system_reserved_gb}
            onChange={(v) => setMemory({ ...memory, system_reserved_gb: v })}
            min={0}
            max={128}
            step={0.5}
            unit="GB"
          />
          <NumberInput
            label="Stack Overhead"
            value={memory.stack_overhead_gb}
            onChange={(v) => setMemory({ ...memory, stack_overhead_gb: v })}
            min={0}
            max={32}
            step={0.5}
            unit="GB"
          />
          <NumberInput
            label="Scan Interval"
            value={memory.scan_interval_s}
            onChange={(v) => setMemory({ ...memory, scan_interval_s: v })}
            min={0.5}
            max={60}
            step={0.5}
            unit="seconds"
          />
        </div>
      </Card>

      {/* Registry Paths Card */}
      <Card
        title="Registry Paths"
        description="Directories scanned for model discovery."
        dirty={registryDirty}
        onSave={() => saveSection('registry')}
      >
        <div className="space-y-2">
          {registry.watched_paths.map((path, i) => (
            <div key={i} className="flex items-center gap-2 group">
              <code className="flex-1 rounded-md bg-gray-50 dark:bg-gray-900 border border-gray-200 dark:border-gray-600 px-3 py-1.5 text-xs text-gray-700 dark:text-gray-300 font-mono">
                {path}
              </code>
              <button
                onClick={() => removeRegistryPath(i)}
                className="rounded p-1 text-gray-400 hover:text-red-500 dark:text-gray-500 dark:hover:text-red-400 opacity-0 group-hover:opacity-100 transition-opacity"
                title="Remove path"
              >
                <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>
          ))}
          <div className="flex items-center gap-2 mt-3">
            <input
              type="text"
              value={newPath}
              onChange={(e) => setNewPath(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') addRegistryPath(); }}
              placeholder="/path/to/models"
              className="flex-1 rounded-md border border-gray-200 dark:border-gray-600 bg-white dark:bg-gray-700 px-3 py-1.5 text-xs text-gray-900 dark:text-white placeholder-gray-400 dark:placeholder-gray-500 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500 font-mono"
            />
            <button
              onClick={addRegistryPath}
              disabled={!newPath.trim()}
              className="rounded-md px-3 py-1.5 text-xs font-medium bg-gray-100 dark:bg-gray-700 text-gray-600 dark:text-gray-300 hover:bg-gray-200 dark:hover:bg-gray-600 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
            >
              Add
            </button>
          </div>
        </div>
      </Card>

      {/* Services Card */}
      <Card
        title="Services"
        description="Built-in services registered with Stack."
        dirty={servicesDirty}
        onSave={() => saveSection('builtin_services')}
      >
        <div className="overflow-x-auto -mx-5 px-5">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-gray-100 dark:border-gray-700 text-left">
                <th className="pb-2 pr-3 font-medium text-gray-500 dark:text-gray-400">Name</th>
                <th className="pb-2 pr-3 font-medium text-gray-500 dark:text-gray-400">Type</th>
                <th className="pb-2 pr-3 font-medium text-gray-500 dark:text-gray-400">Backend</th>
                <th className="pb-2 pr-3 font-medium text-gray-500 dark:text-gray-400 text-right">VRAM</th>
                <th className="pb-2 font-medium text-gray-500 dark:text-gray-400 text-right">Port</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-50 dark:divide-gray-700/50">
              {services.map((svc, i) => (
                <tr key={svc.id} className="group">
                  <td className="py-2 pr-3">
                    <div className="font-medium text-gray-900 dark:text-white">{svc.name}</div>
                    <div className="text-[10px] text-gray-400 dark:text-gray-500 font-mono">{svc.id}</div>
                  </td>
                  <td className="py-2 pr-3">
                    <span className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-medium ${
                      svc.type === 'llm' ? 'bg-blue-50 dark:bg-blue-900/30 text-blue-600 dark:text-blue-400' :
                      svc.type === 'stt' ? 'bg-amber-50 dark:bg-amber-900/30 text-amber-600 dark:text-amber-400' :
                      svc.type === 'tts' ? 'bg-purple-50 dark:bg-purple-900/30 text-purple-600 dark:text-purple-400' :
                      svc.type === 'music' ? 'bg-pink-50 dark:bg-pink-900/30 text-pink-600 dark:text-pink-400' :
                      'bg-gray-50 dark:bg-gray-700 text-gray-600 dark:text-gray-400'
                    }`}>
                      {svc.type.toUpperCase()}
                    </span>
                  </td>
                  <td className="py-2 pr-3 text-gray-600 dark:text-gray-400 font-mono">{svc.backend}</td>
                  <td className="py-2 pr-3 text-right text-gray-600 dark:text-gray-400">{svc.estimated_vram_gb} GB</td>
                  <td className="py-2 text-right text-gray-600 dark:text-gray-400 font-mono">{svc.port}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Danger Zone Card */}
      <div className="rounded-xl border-2 border-red-200 dark:border-red-900/50 bg-white dark:bg-gray-800">
        <div className="px-5 py-4">
          <h3 className="text-sm font-semibold text-red-600 dark:text-red-400">Danger Zone</h3>
          <p className="mt-0.5 text-xs text-gray-500 dark:text-gray-400">
            Reload configuration from disk. This will discard any in-memory changes and re-read config.yaml.
          </p>
        </div>
        <div className="border-t border-red-100 dark:border-red-900/30 px-5 py-3">
          <button
            onClick={handleReload}
            className="rounded-lg border border-red-300 dark:border-red-800 bg-white dark:bg-gray-900 px-4 py-1.5 text-xs font-medium text-red-600 dark:text-red-400 hover:bg-red-50 dark:hover:bg-red-900/20 transition-colors"
          >
            Reload from Disk
          </button>
        </div>
      </div>
    </div>
  );
}
