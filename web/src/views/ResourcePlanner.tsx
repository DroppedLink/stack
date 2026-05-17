import { useState } from 'react';
import { ModelInfo, EvaluateResponse } from '../types';
import { api } from '../api';

export function ResourcePlanner({
  models,
  onRefresh,
}: {
  models: ModelInfo[];
  onRefresh: () => void;
}) {
  const [wanted, setWanted] = useState<ModelInfo[]>([]);
  const [planResult, setPlanResult] = useState<EvaluateResponse | null>(null);
  const [executing, setExecuting] = useState(false);
  const [evaluating, setEvaluating] = useState(false);

  const available = models.filter((m) => !wanted.find((w) => w.id === m.id));
  const totalRequired = wanted.reduce((sum, m) => sum + m.estimated_vram, 0);

  function addToWanted(model: ModelInfo) {
    if (!wanted.find((m) => m.id === model.id)) {
      setWanted([...wanted, model]);
    }
  }

  function removeFromWanted(modelId: string) {
    setWanted(wanted.filter((m) => m.id !== modelId));
  }

  async function evaluatePlan() {
    if (wanted.length === 0) return;
    setPlanResult(null);
    setEvaluating(true);
    try {
      const result = await api.evaluate(wanted[0].id);
      setPlanResult(result);
    } catch {
      alert('Failed to evaluate');
    } finally {
      setEvaluating(false);
    }
  }

  async function executePlan() {
    if (wanted.length === 0) return;
    setExecuting(true);
    try {
      const plan = await api.createPlan(
        wanted.map((m) => ({ action: 'start', model_id: m.id }))
      );
      const result = await api.executePlan(plan.plan_id);
      alert(`Plan executed: ${result.results.map((r: any) => `${r.model_id}: ${r.status}`).join(', ')}`);
      setWanted([]);
      setPlanResult(null);
      onRefresh();
    } catch (e: any) {
      alert(e?.detail?.message || 'Plan execution failed');
    } finally {
      setExecuting(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-6">
        {/* Available models */}
        <div>
          <h3 className="mb-3 text-sm font-medium text-gray-400 uppercase tracking-wide">Available Models</h3>
          <div className="space-y-1">
            {available.map((model) => (
              <div
                key={model.id}
                className="flex items-center justify-between rounded border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 px-3 py-2"
              >
                <div>
                  <span className="text-sm font-medium">{model.name}</span>
                  <span className="ml-2 text-xs text-gray-500">{(model.estimated_vram / 1024 ** 3).toFixed(1)} GB</span>
                </div>
                <button
                  onClick={() => addToWanted(model)}
                  className="text-xs text-blue-400 hover:text-blue-300"
                >
                  + Add
                </button>
              </div>
            ))}
            {available.length === 0 && (
              <div className="py-4 text-center text-sm text-gray-500">No available models</div>
            )}
          </div>
        </div>

        {/* Wanted list */}
        <div>
          <h3 className="mb-3 text-sm font-medium text-gray-400 uppercase tracking-wide">
            Want to Run ({(totalRequired / 1024 ** 3).toFixed(1)} GB total)
          </h3>
          <div className="space-y-1">
            {wanted.map((model) => (
              <div
                key={model.id}
                className="flex items-center justify-between rounded border border-blue-500/30 bg-blue-500/5 px-3 py-2"
              >
                <span className="text-sm font-medium">{model.name}</span>
                <div className="flex items-center gap-2">
                  <span className="text-xs text-gray-500">{(model.estimated_vram / 1024 ** 3).toFixed(1)} GB</span>
                  <button
                    onClick={() => removeFromWanted(model.id)}
                    className="text-xs text-red-400 hover:text-red-300"
                  >
                    Remove
                  </button>
                </div>
              </div>
            ))}
            {wanted.length === 0 && (
              <div className="py-4 text-center text-sm text-gray-500">
                Add models from the left to plan
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Plan actions */}
      {wanted.length > 0 && (
        <div className="flex items-center gap-3">
          <button
            onClick={evaluatePlan}
            disabled={evaluating}
            className="rounded px-4 py-2 text-sm bg-gray-800 border border-gray-700 hover:border-gray-600 transition-colors disabled:opacity-50"
          >
            {evaluating ? 'Evaluating...' : 'Evaluate Plan'}
          </button>
          <button
            onClick={executePlan}
            disabled={executing}
            className="rounded px-4 py-2 text-sm bg-blue-600 hover:bg-blue-500 disabled:opacity-50 transition-colors"
          >
            {executing ? 'Executing...' : 'Apply Plan'}
          </button>
        </div>
      )}

      {/* Evaluation result */}
      {evaluating && (
        <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-4 animate-pulse">
          <div className="flex items-center gap-3">
            <div className="h-4 w-4 rounded-full border-2 border-amber-500 border-t-transparent animate-spin" />
            <span className="text-sm text-amber-600 dark:text-amber-400">Evaluating resource plan...</span>
          </div>
        </div>
      )}
      {planResult && (
        <div className={`rounded-lg border p-4 ${planResult.feasible ? 'border-emerald-500/30 bg-emerald-500/5' : 'border-red-500/30 bg-red-500/5'}`}>
          <div className="font-medium">
            {planResult.feasible
              ? `Feasible — ${planResult.required_memory_gb.toFixed(1)} GB required, ${planResult.available_memory_gb.toFixed(1)} GB available`
              : `Not feasible — ${planResult.required_memory_gb.toFixed(1)} GB required, only ${planResult.available_memory_gb.toFixed(1)} GB available`}
          </div>
          {planResult.conflicts.length > 0 && (
            <div className="mt-2 text-sm text-gray-400">
              <span>Stop these to make room:</span>
              {planResult.conflicts.map((c) => (
                <div key={c.model_id} className="ml-2">
                  {c.model_id} — {c.memory_reclaim_gb.toFixed(1)} GB (priority {c.priority})
                </div>
              ))}
            </div>
          )}
          {planResult.alternatives.length > 0 && (
            <div className="mt-2 text-sm text-gray-400">
              <span>Alternatives that fit:</span>
              {planResult.alternatives.map((a) => (
                <div key={a.model_id} className="ml-2">
                  {a.model_id} — {a.required_memory_gb.toFixed(1)} GB: {a.note}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
