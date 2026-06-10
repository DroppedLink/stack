import { useState, useEffect, useRef } from 'react';
import type { MusicConfigCard, MusicConfig, MusicPreset, LoRAModel } from '../types';
import { api } from '../api';
import { MusicToolbar } from '../components/MusicToolbar';
import { MusicChatPanel } from '../components/MusicChatPanel';
import { MusicConfigPanel } from '../components/MusicConfigPanel';
import { MusicLibrary } from '../components/MusicLibrary';
import { LoRAStylePicker } from '../components/LoRAStylePicker';
import { useToast } from '../components/Toast';

interface Props {
  aceStepRunning: boolean;
  onStart: (id: string) => void;
  onManualMode: () => void;
  applyTemplate?: { category: string; config: Record<string, unknown> } | null;
  onTemplateApplied?: () => void;
}

let cardIdCounter = 0;
function nextCardId() {
  return `card-${++cardIdCounter}-${Date.now()}`;
}

export function MusicWizard({ aceStepRunning, onStart, onManualMode, applyTemplate, onTemplateApplied }: Props) {
  const [cards, setCards] = useState<MusicConfigCard[]>([]);
  const [selectedCardId, setSelectedCardId] = useState<string | null>(null);
  const [language, setLanguage] = useState(() => localStorage.getItem('music-language') || 'English');
  const [showLibrary, setShowLibrary] = useState(false);
  const [loras, setLoras] = useState<LoRAModel[]>([]);
  const [pendingLora, setPendingLora] = useState<{ name: string; strength: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const timeoutsRef = useRef<ReturnType<typeof setTimeout>[]>([]);
  const { addToast } = useToast();

  const selectedCard = cards.find((c) => c.id === selectedCardId) ?? null;

  useEffect(() => {
    return () => {
      timeoutsRef.current.forEach(clearTimeout);
    };
  }, []);

  useEffect(() => {
    if (applyTemplate?.category === 'music' && applyTemplate.config) {
      const cfg = applyTemplate.config as unknown as MusicConfig;
      const id = addCard(cfg, 'manual');
      setSelectedCardId(id);
      onTemplateApplied?.();
    }
  }, [applyTemplate]);

  useEffect(() => {
    api.fetchLoRAs().then(setLoras).catch((e) => {
      console.error('Failed to load LoRAs:', e);
      setError('Failed to load LoRA styles. Please try again.');
    });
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
    setCards((prev) => [...prev, { id, config, source, selected: false, generating: false, generationId: null, editing: false, error: undefined }]);
    return id;
  }

  function handleConfigGenerated(config: MusicConfig) {
    const applied = pendingLora
      ? { ...config, lora_name: pendingLora.name, lora_strength: pendingLora.strength }
      : config;
    const id = addCard(applied, 'llm');
    setSelectedCardId(id);
    setPendingLora(null);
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
      if (result.auto_started) {
        addToast('ACE-Step auto-started — generation will begin shortly', 'info');
      }
      setCards((prev) => prev.map((c) => c.id === id ? { ...c, generationId: result.id } : c));

      let pollAttempts = 0;
      const MAX_POLL_ATTEMPTS = 60;
      const poll = async () => {
        pollAttempts++;
        if (pollAttempts > MAX_POLL_ATTEMPTS) {
          setCards((prev) => prev.map((c) => c.id === id ? { ...c, generating: false, error: 'Generation timed out. Please try again.' } : c));
          return;
        }
        try {
          const gen = await api.getMusicGeneration(result.id);
          if (gen.status === 'completed' || gen.status === 'failed') {
            const errMsg = gen.status === 'failed' ? 'Generation failed. Please try again.' : undefined;
            setCards((prev) => prev.map((c) => c.id === id ? { ...c, generating: false, error: errMsg } : c));
            return;
          }
          const tid = setTimeout(poll, 3000);
          timeoutsRef.current.push(tid);
        } catch (e) {
          console.error('Polling error:', e);
          setCards((prev) => prev.map((c) => c.id === id ? { ...c, generating: false, error: 'Failed to check generation status.' } : c));
        }
      };
      const initialTid = setTimeout(poll, 2000);
      timeoutsRef.current.push(initialTid);
    } catch (e) {
      console.error('Failed to start generation:', e);
      setCards((prev) => prev.map((c) => c.id === id ? { ...c, generating: false, error: 'Failed to start generation.' } : c));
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

  async function handleSavePreset(id: string, name: string) {
    const card = cards.find((c) => c.id === id);
    if (!card) return;
    try {
      await api.createMusicPreset({ name, config: card.config });
    } catch (e) {
      console.error('Failed to save preset:', e);
      addToast('Failed to save preset. Please try again.', 'error');
      setError('Failed to save preset. Please try again.');
    }
  }

  async function handleSchedule(id: string, scheduledFor: string) {
    const card = cards.find((c) => c.id === id);
    if (!card) return;
    try {
      const result = await api.scheduleMusicGeneration(card.config, scheduledFor);
      addToast(`Scheduled for ${new Date(result.scheduled_for).toLocaleString()}`, 'success');
    } catch (e: any) {
      addToast(e?.detail || 'Failed to schedule generation', 'error');
    }
  }

  async function handleBatchGenerate() {
    const generatingCards = cards.filter((c) => !c.generating);
    if (generatingCards.length < 2) return;

    try {
      const result = await api.generateMusicBatch(generatingCards.map((c) => c.config));
      if (result.generations.length === 0) {
        addToast('Batch generation returned no results', 'error');
        return;
      }

      // Assign generation IDs to cards and start polling
      result.generations.forEach((gen, idx) => {
        const card = generatingCards[idx];
        if (!card || !gen.id) return;
        const cardId = card.id;
        const genId = gen.id;

        setCards((prev) => prev.map((c) => c.id === cardId ? { ...c, generating: true, generationId: genId } : c));

        let pollAttempts = 0;
        const MAX_POLL_ATTEMPTS = 60;
        const poll = async () => {
          pollAttempts++;
          if (pollAttempts > MAX_POLL_ATTEMPTS) {
            setCards((prev) => prev.map((c) => c.id === cardId ? { ...c, generating: false, error: 'Generation timed out.' } : c));
            return;
          }
          try {
            const status = await api.getMusicGeneration(genId);
            if (status.status === 'completed' || status.status === 'failed') {
              const errMsg = status.status === 'failed' ? 'Generation failed.' : undefined;
              setCards((prev) => prev.map((c) => c.id === cardId ? { ...c, generating: false, error: errMsg } : c));
              return;
            }
            const tid = setTimeout(poll, 3000);
            timeoutsRef.current.push(tid);
          } catch {
            setCards((prev) => prev.map((c) => c.id === cardId ? { ...c, generating: false, error: 'Status check failed.' } : c));
          }
        };
        const initialTid = setTimeout(poll, 2000);
        timeoutsRef.current.push(initialTid);
      });

      addToast(`Batch: ${result.generations.length} generations started`, 'info');
    } catch (e: any) {
      addToast(e?.detail || 'Batch generation failed', 'error');
    }
  }

  async function handleSaveAsTemplate() {
    const name = window.prompt('Template name:');
    if (!name?.trim()) return;
    const config = selectedCard?.config ?? cards[0]?.config;
    if (!config) { addToast('No config to save', 'error'); return; }
    try {
      await api.createTemplate({ name: name.trim(), category: 'music', config: JSON.stringify(config) });
      addToast('Template saved', 'success');
    } catch { addToast('Failed to save template', 'error'); }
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
        showLibrary={showLibrary}
        onToggleLibrary={() => setShowLibrary(!showLibrary)}
        cardCount={cards.length}
        onBatchGenerate={handleBatchGenerate}
      />
      {error && (
        <div className="flex items-center justify-between border-b border-red-200 dark:border-red-800 bg-red-50 dark:bg-red-900/30 px-4 py-2">
          <p className="text-xs text-red-600 dark:text-red-400">{error}</p>
          <button onClick={() => setError(null)} className="ml-3 text-xs text-red-600 dark:text-red-400 hover:text-red-500 dark:hover:text-red-300">&times;</button>
        </div>
      )}
      <div className="flex items-center border-b border-gray-200 dark:border-gray-800 px-4 py-1">
        <button onClick={handleSaveAsTemplate} className="rounded border border-gray-200 dark:border-gray-700 px-2 py-1 text-[11px] text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors">Save as Template</button>
      </div>
      <div className="flex flex-1 overflow-hidden">
        {showLibrary ? (
          <div className="w-full">
            <MusicLibrary />
          </div>
        ) : (
        <>
        <div className="flex w-3/5 flex-col">
          <LoRAStylePicker
            loras={loras}
            selectedLora={selectedCard?.config.lora_name ?? pendingLora?.name ?? ''}
            isPending={!selectedCardId && !!pendingLora}
            onSelect={(name, strength) => {
              if (selectedCardId) {
                setCards((prev) => prev.map((c) => c.id === selectedCardId ? { ...c, config: { ...c.config, lora_name: name, lora_strength: strength } } : c));
                setPendingLora(null);
              } else {
                setPendingLora(name ? { name, strength } : null);
              }
            }}
          />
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
            loras={loras}
            onSelect={handleSelect}
            onUpdate={handleUpdate}
            onDelete={handleDelete}
            onClone={handleClone}
            onGenerate={handleGenerate}
            onSchedule={handleSchedule}
            onSendToLLM={handleSendToLLM}
            onSavePreset={handleSavePreset}
          />
        </div>
        </>
        )}
      </div>
    </div>
  );
}
