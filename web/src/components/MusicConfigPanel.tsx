import type { MusicConfigCard, MusicConfig, LoRAModel } from '../types';
import { MusicConfigCard as MusicConfigCardComponent } from './MusicConfigCard';

interface Props {
  cards: MusicConfigCard[];
  loras: LoRAModel[];
  onSelect: (id: string) => void;
  onUpdate: (id: string, config: MusicConfig) => void;
  onDelete: (id: string) => void;
  onClone: (id: string) => void;
  onGenerate: (id: string) => void;
  onSchedule?: (id: string, scheduledFor: string) => void;
  onSendToLLM: (id: string) => void;
  onSavePreset: (id: string, name: string) => void;
}

export function MusicConfigPanel({ cards, loras, onSelect, onUpdate, onDelete, onClone, onGenerate, onSchedule, onSendToLLM, onSavePreset }: Props) {
  return (
    <div className="flex h-full flex-col border-l border-gray-200 dark:border-gray-800">
      <div className="flex items-center justify-between border-b border-gray-200 dark:border-gray-800 px-4 py-2">
        <h2 className="text-sm font-medium text-gray-700 dark:text-gray-300">Song Configs</h2>
        <span className="text-xs text-gray-400 dark:text-gray-600">{cards.length} {cards.length === 1 ? 'config' : 'configs'}</span>
      </div>
      <div className="flex-1 overflow-y-auto p-3 space-y-3">
        {cards.length === 0 ? (
          <div className="flex h-full items-center justify-center">
            <p className="text-xs text-gray-400 dark:text-gray-600 text-center">Chat with the AI to<br />create your first config</p>
          </div>
        ) : (
          cards.map((card) => (
            <MusicConfigCardComponent
              key={card.id}
              card={card}
              loras={loras}
              onSelect={() => onSelect(card.id)}
              onUpdate={(config) => onUpdate(card.id, config)}
              onDelete={() => onDelete(card.id)}
              onClone={() => onClone(card.id)}
              onGenerate={() => onGenerate(card.id)}
              onSchedule={onSchedule ? (scheduledFor) => onSchedule(card.id, scheduledFor) : undefined}
              onSendToLLM={() => onSendToLLM(card.id)}
              onSavePreset={(name) => onSavePreset(card.id, name)}
            />
          ))
        )}
      </div>
    </div>
  );
}
