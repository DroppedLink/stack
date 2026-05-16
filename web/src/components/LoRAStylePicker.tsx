import type { LoRAModel, MusicConfig } from '../types';

interface Props {
  loras: LoRAModel[];
  selectedLora: string;
  isPending?: boolean;
  onSelect: (loraName: string, strength: number) => void;
}

export function LoRAStylePicker({ loras, selectedLora, isPending, onSelect }: Props) {
  if (loras.length === 0) return null;

  return (
    <div className="border-b border-gray-200 dark:border-gray-800 px-4 py-2">
      <div className="flex items-center gap-2 mb-1.5">
        <span className="text-[10px] uppercase tracking-wider text-gray-400 dark:text-gray-500">Style Models</span>
        <span className="text-[10px] text-gray-300 dark:text-gray-600">({loras.length})</span>
      </div>
      <div className="flex gap-2 overflow-x-auto pb-1 scrollbar-thin">
        <button
          onClick={() => onSelect('', 1.0)}
          className={`flex-shrink-0 rounded-lg border px-3 py-1.5 text-xs transition-colors ${
            selectedLora === ''
              ? 'border-gray-300 dark:border-gray-600 bg-gray-100 dark:bg-gray-800 text-gray-800 dark:text-gray-200'
              : 'border-gray-200 dark:border-gray-800 text-gray-400 dark:text-gray-500 hover:border-gray-300 dark:hover:border-gray-700 hover:text-gray-600 dark:hover:text-gray-300'
          }`}
        >
          Base Model
        </button>
        {loras.map((lora) => (
          <button
            key={lora.name}
            onClick={() => onSelect(lora.name, lora.strength)}
            className={`flex-shrink-0 rounded-lg border px-3 py-1.5 text-xs transition-colors ${
              selectedLora === lora.name
                ? 'border-violet-500 bg-violet-500/10 text-violet-700 dark:text-violet-300'
                : 'border-gray-200 dark:border-gray-800 text-gray-500 dark:text-gray-400 hover:border-gray-300 dark:hover:border-gray-700 hover:text-gray-700 dark:hover:text-gray-200'
            }`}
            title={lora.description || lora.name}
          >
            <span>{lora.display_name}</span>
            {lora.size_mb > 0 && (
              <span className="ml-1 text-gray-300 dark:text-gray-600">{lora.size_mb > 100 ? `${Math.round(lora.size_mb)}MB` : `${lora.size_mb.toFixed(0)}MB`}</span>
            )}
          </button>
        ))}
      </div>
      {selectedLora && (() => {
        const active = loras.find(l => l.name === selectedLora);
        if (!active) return null;
        return (
          <div className="mt-1 flex items-center gap-2">
            {active.trigger_words && (
              <span className="text-[10px] text-gray-400 dark:text-gray-600 truncate" title={active.trigger_words}>
                Trigger: {active.trigger_words}
              </span>
            )}
            {active.description && !active.trigger_words && (
              <span className="text-[10px] text-gray-400 dark:text-gray-600 truncate">{active.description}</span>
            )}
          </div>
        );
      })()}
      {isPending && selectedLora && (
        <p className="mt-1 text-[10px] text-violet-600/70 dark:text-violet-400/70">Will apply to next generated song</p>
      )}
    </div>
  );
}
