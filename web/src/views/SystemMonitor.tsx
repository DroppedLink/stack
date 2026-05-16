import { SystemStatus } from '../types';

function formatBytes(gb: number) {
  return `${gb.toFixed(1)} GB`;
}

export function SystemMonitor({ status }: { status: SystemStatus | null }) {
  if (!status) {
    return <div className="p-8 text-gray-500">Connecting...</div>;
  }

  const { memory, hardware } = status;

  return (
    <div className="space-y-6">
      {/* Memory breakdown */}
      <div className="rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4">
        <h3 className="mb-3 text-sm font-medium text-gray-400 uppercase tracking-wide">Memory (/proc/meminfo)</h3>
        <div className="grid grid-cols-2 gap-4">
          <Metric label="Total" value={formatBytes(memory.total_gb)} />
          <Metric label="Available" value={formatBytes(memory.available_gb)} />
          <Metric label="Used by Models" value={formatBytes(memory.used_by_models_gb)} />
          <Metric label="System Reserved" value={formatBytes(memory.system_reserved_gb)} />
          <Metric label="Usable Pool" value={formatBytes(memory.usable_pool_gb)} />
          <Metric
            label="Free for Models"
            value={formatBytes(memory.usable_pool_gb - memory.used_by_models_gb)}
          />
        </div>
        {/* Memory bar */}
        <div className="mt-4">
          <div className="h-4 w-full overflow-hidden rounded bg-gray-200 dark:bg-gray-800">
            <div className="flex h-full">
              <div
                className="bg-blue-600"
                style={{ width: `${(memory.used_by_models_gb / memory.total_gb) * 100}%` }}
                title={`Models: ${formatBytes(memory.used_by_models_gb)}`}
              />
              <div
                className="bg-gray-400 dark:bg-gray-600"
                style={{ width: `${(memory.system_reserved_gb / memory.total_gb) * 100}%` }}
                title={`Reserved: ${formatBytes(memory.system_reserved_gb)}`}
              />
            </div>
          </div>
          <div className="mt-1 flex justify-between text-xs text-gray-500">
            <span>0 GB</span>
            <span>{formatBytes(memory.total_gb)}</span>
          </div>
        </div>
      </div>

      {/* Hardware info */}
      <div className="rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4">
        <h3 className="mb-3 text-sm font-medium text-gray-400 uppercase tracking-wide">Hardware</h3>
        <div className="grid grid-cols-2 gap-4">
          <Metric label="GPU" value={hardware.gpu} />
          <Metric label="Compute Capability" value={hardware.compute_capability} />
          <Metric label="CUDA Version" value={hardware.cuda_version} />
          <Metric label="CPU Cores" value={String(hardware.cpu_cores)} />
          <Metric label="Architecture" value={hardware.architecture} />
        </div>
      </div>

      {/* Active capabilities */}
      <div className="rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-4">
        <h3 className="mb-3 text-sm font-medium text-gray-400 uppercase tracking-wide">Active Capabilities</h3>
        <div className="flex flex-wrap gap-2">
          {Object.entries(status.capabilities).map(([key, enabled]) => (
            <span
              key={key}
              className={`rounded px-2 py-1 text-xs ${
                enabled
                  ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/30'
                  : 'bg-gray-800 text-gray-500 border border-gray-700'
              }`}
            >
              {key.replace(/_/g, ' ')}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-xs text-gray-500">{label}</div>
      <div className="text-sm font-medium">{value}</div>
    </div>
  );
}
