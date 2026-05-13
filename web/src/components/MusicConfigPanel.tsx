import type { MusicConfigCard, MusicConfig } from '../types';
import { MusicConfigCard as MusicConfigCardComponent } from './MusicConfigCard';

interface Props {
  cards: MusicConfigCard[];
  onSelect: (id: string) => void;
  onUpdate: (id: string, config: MusicConfig) => void;
  onDelete: (id: string) => void;
  onClone: (id: string) => void;
  onGenerate: (id: string) => void;
  onSendToLLM: (id: string) => void;
}

export function MusicConfigPanel({ cards, onSelect, onUpdate, onDelete, onClone, onGenerate, onSendToLLM }: Props) {
  return (
    <div className="flex h-full flex-col border-l border-gray-800">
      <div className="flex items-center justify-between border-b border-gray-800 px-4 py-2">
        <h2 className="text-sm font-medium text-gray-300">Song Configs</h2>
        <span className="text-xs text-gray-600">{cards.length} {cards.length === 1 ? 'config' : 'configs'}</span>
      </div>
      <div className="flex-1 overflow-y-auto p-3 space-y-3">
        {cards.length === 0 ? (
          <div className="flex h-full items-center justify-center">
            <p className="text-xs text-gray-600 text-center">Chat with the AI to<br />create your first config</p>
          </div>
        ) : (
          cards.map((card) => (
            <MusicConfigCardComponent
              key={card.id}
              card={card}
              onSelect={() => onSelect(card.id)}
              onUpdate={(config) => onUpdate(card.id, config)}
              onDelete={() => onDelete(card.id)}
              onClone={() => onClone(card.id)}
              onGenerate={() => onGenerate(card.id)}
              onSendToLLM={() => onSendToLLM(card.id)}
            />
          ))
        )}
      </div>
    </div>
  );
}
