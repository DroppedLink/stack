import { useState, useEffect, useRef } from 'react';
import type { MusicConfigCard, MusicConfig, MusicPreset } from '../types';
import { api } from '../api';
import { MusicToolbar } from '../components/MusicToolbar';
import { MusicChatPanel } from '../components/MusicChatPanel';
import { MusicConfigPanel } from '../components/MusicConfigPanel';

interface Props {
  aceStepRunning: boolean;
  onStart: (id: string) => void;
  onManualMode: () => void;
}

let cardIdCounter = 0;
function nextCardId() {
  return `card-${++cardIdCounter}-${Date.now()}`;
}

export function MusicWizard({ aceStepRunning, onStart, onManualMode }: Props) {
  const [cards, setCards] = useState<MusicConfigCard[]>([]);
  const [selectedCardId, setSelectedCardId] = useState<string | null>(null);
  const [language, setLanguage] = useState(() => localStorage.getItem('music-language') || 'English');
  const timeoutsRef = useRef<ReturnType<typeof setTimeout>[]>([]);

  const selectedCard = cards.find((c) => c.id === selectedCardId) ?? null;

  useEffect(() => {
    return () => {
      timeoutsRef.current.forEach(clearTimeout);
    };
  }, []);

  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === 'Escape') setSelectedCardId(null);
    }
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, []);

  function addCard(config: MusicConfig, source: MusicConfigCard['source'] = 'llm'): string {
    const id = nextCardId();
    setCards((prev) => [...prev, { id, config, source, selected: false, generating: false, generationId: null, editing: false }]);
    return id;
  }

  function handleConfigGenerated(config: MusicConfig) {
    const id = addCard(config, 'llm');
    setSelectedCardId(id);
  }

  function handleConfigUpdated(config: MusicConfig) {
    if (!selectedCardId) return;
    setCards((prev) => prev.map((c) => c.id === selectedCardId ? { ...c, config } : c));
  }

  function handleSelect(id: string) {
    setCards((prev) => prev.map((c) => ({ ...c, selected: c.id === id })));
    setSelectedCardId(id);
  }

  function handleUpdate(id: string, config: MusicConfig) {
    setCards((prev) => prev.map((c) => c.id === id ? { ...c, config } : c));
  }

  function handleDelete(id: string) {
    setCards((prev) => prev.filter((c) => c.id !== id));
    if (selectedCardId === id) setSelectedCardId(null);
  }

  function handleClone(id: string) {
    const card = cards.find((c) => c.id === id);
    if (!card) return;
    const newId = addCard({ ...card.config, title: `${card.config.title} (Copy)` }, 'cloned');
    setSelectedCardId(newId);
  }

  async function handleGenerate(id: string) {
    const card = cards.find((c) => c.id === id);
    if (!card) return;

    setCards((prev) => prev.map((c) => c.id === id ? { ...c, generating: true } : c));

    try {
      const result = await api.generateMusic(card.config);
      setCards((prev) => prev.map((c) => c.id === id ? { ...c, generationId: result.id } : c));

      const poll = async () => {
        try {
          const gen = await api.getMusicGeneration(result.id);
          if (gen.status === 'completed' || gen.status === 'failed') {
            setCards((prev) => prev.map((c) => c.id === id ? { ...c, generating: false } : c));
            return;
          }
          const tid = setTimeout(poll, 3000);
          timeoutsRef.current.push(tid);
        } catch {
          setCards((prev) => prev.map((c) => c.id === id ? { ...c, generating: false } : c));
        }
      };
      const initialTid = setTimeout(poll, 2000);
      timeoutsRef.current.push(initialTid);
    } catch {
      setCards((prev) => prev.map((c) => c.id === id ? { ...c, generating: false } : c));
    }
  }

  function handleSendToLLM(id: string) {
    setCards((prev) => prev.map((c) => ({ ...c, selected: c.id === id })));
    setSelectedCardId(id);
  }

  function handleLoadPreset(preset: MusicPreset) {
    const id = addCard(preset.config, 'manual');
    setSelectedCardId(id);
  }

  return (
    <div className="flex h-full flex-col">
      <MusicToolbar
        language={language}
        onLanguageChange={setLanguage}
        onLoadPreset={handleLoadPreset}
        onManualMode={onManualMode}
        aceStepRunning={aceStepRunning}
        onStartAceStep={() => onStart('ace-step')}
      />
      <div className="flex flex-1 overflow-hidden">
        <div className="w-3/5">
          <MusicChatPanel
            selectedCard={selectedCard}
            language={language}
            onConfigGenerated={handleConfigGenerated}
            onConfigUpdated={handleConfigUpdated}
          />
        </div>
        <div className="w-2/5">
          <MusicConfigPanel
            cards={cards}
            onSelect={handleSelect}
            onUpdate={handleUpdate}
            onDelete={handleDelete}
            onClone={handleClone}
            onGenerate={handleGenerate}
            onSendToLLM={handleSendToLLM}
          />
        </div>
      </div>
    </div>
  );
}
