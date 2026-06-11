import type { LoRAModel } from '../../types';

interface Props {
  loras: LoRAModel[];
  selectedLora: string;
  loraStrength: number;
  onSelect: (name: string, strength: number) => void;
  onBack: () => void;
  onNext: () => void;
}

export function StepStyle({ loras, selectedLora, loraStrength, onSelect, onBack, onNext }: Props) {
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <div className="text-center space-y-1">
        <h2 className="text-lg font-semibold text-gray-800 dark:text-gray-200">Choose a Style</h2>
        <p className="text-xs text-gray-500 dark:text-gray-400">
          {loras.length > 0
            ? 'Pick a LoRA style model to apply a visual aesthetic, or use the base model.'
            : 'No LoRA style models found. Using the base model.'}
        </p>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
        {/* Base model card */}
        <button
          onClick={() => onSelect('', 1.0)}
          className={`rounded-lg border p-3 text-left transition-colors ${
            selectedLora === ''
              ? 'border-pink-500 bg-pink-50 dark:bg-pink-900/20 ring-1 ring-pink-500/30'
              : 'border-gray-200 dark:border-gray-700 hover:border-gray-300 dark:hover:border-gray-600'
          }`}
        >
          <div className="text-xs font-medium text-gray-800 dark:text-gray-200">No Style</div>
          <div className="text-[10px] text-gray-500 dark:text-gray-400 mt-0.5">Use the base model</div>
        </button>

        {loras.map((lora) => (
          <button
            key={lora.name}
            onClick={() => onSelect(lora.name, lora.strength)}
            className={`rounded-lg border p-3 text-left transition-colors ${
              selectedLora === lora.name
                ? 'border-pink-500 bg-pink-50 dark:bg-pink-900/20 ring-1 ring-pink-500/30'
                : 'border-gray-200 dark:border-gray-700 hover:border-gray-300 dark:hover:border-gray-600'
            }`}
          >
            <div className="text-xs font-medium text-gray-800 dark:text-gray-200">{lora.display_name}</div>
            {lora.description && (
              <div className="text-[10px] text-gray-500 dark:text-gray-400 mt-0.5 line-clamp-2">{lora.description}</div>
            )}
            <div className="flex items-center gap-2 mt-1.5">
              {lora.trigger_words && (
                <span className="text-[9px] text-gray-400 dark:text-gray-500 truncate" title={lora.trigger_words}>
                  {lora.trigger_words.split(',').slice(0, 2).join(', ')}
                </span>
              )}
              {lora.size_mb > 0 && (
                <span className="text-[9px] text-gray-300 dark:text-gray-600 ml-auto">
                  {lora.size_mb > 100 ? `${Math.round(lora.size_mb)}MB` : `${lora.size_mb.toFixed(0)}MB`}
                </span>
              )}
            </div>
          </button>
        ))}
      </div>

      {/* Strength slider when LoRA selected */}
      {selectedLora && (
        <div className="flex items-center gap-3 rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-3">
          <label className="text-xs text-gray-500 dark:text-gray-400 whitespace-nowrap">Style Strength</label>
          <input
            type="range"
            min="0.1"
            max="1.0"
            step="0.05"
            value={loraStrength}
            onChange={(e) => onSelect(selectedLora, parseFloat(e.target.value))}
            className="flex-1 accent-pink-500"
          />
          <span className="text-xs text-gray-600 dark:text-gray-300 w-8">{loraStrength.toFixed(2)}</span>
        </div>
      )}

      {/* Navigation */}
      <div className="flex justify-between pt-2">
        <button
          onClick={onBack}
          className="rounded-lg border border-gray-200 dark:border-gray-700 px-4 py-2 text-sm text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors"
        >
          ← Back
        </button>
        <button
          onClick={onNext}
          className="rounded-lg bg-pink-600 px-5 py-2 text-sm font-medium text-white hover:bg-pink-500 transition-colors"
        >
          Next: Compose →
        </button>
      </div>
    </div>
  );
}
