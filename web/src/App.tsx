import { useState, useEffect, useCallback } from 'react';
import { ModelInfo } from './types';
import { api } from './api';
import { useWebSocket } from './hooks';
import { ToastProvider, useToast } from './components/Toast';
import { ErrorBoundary } from './components/ErrorBoundary';
import { ThemeProvider, useTheme } from './components/ThemeProvider';
import { Overview } from './views/Overview';
import { ModelCatalog } from './views/ModelCatalog';
import { ModelDetail } from './views/ModelDetail';
import { ResourcePlanner } from './views/ResourcePlanner';
import { SystemMonitor } from './views/SystemMonitor';
import { VoiceStudio } from './views/VoiceStudio';
import { MusicStudio } from './views/MusicStudio';
import { MusicWizard } from './views/MusicWizard';
import { HelpHub } from './views/HelpHub';
import { ChatView } from './views/ChatView';
import { ActivityView } from './views/ActivityView';

type View = 'overview' | 'catalog' | 'voice' | 'music' | 'chat' | 'planner' | 'monitor' | 'help' | 'activity';

const navItems: { key: View; label: string }[] = [
  { key: 'overview', label: 'Overview' },
  { key: 'catalog', label: 'Models' },
  { key: 'voice', label: 'Voice' },
  { key: 'music', label: 'Music' },
  { key: 'chat', label: 'Chat' },
  { key: 'planner', label: 'Planner' },
  { key: 'monitor', label: 'Monitor' },
  { key: 'activity', label: 'Activity' },
  { key: 'help', label: 'Help' },
];

function AppContent() {
  const [view, setView] = useState<View>('overview');
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [selectedModel, setSelectedModel] = useState<ModelInfo | null>(null);
  const [manualMode, setManualMode] = useState(false);
  const { status, connectionState } = useWebSocket('/ws');
  const { addToast } = useToast();
  const { theme, toggle } = useTheme();

  const refreshModels = useCallback(async () => {
    try {
      const list = await api.listModels();
      setModels(list);
    } catch { /* ignore */ }
  }, []);

  useEffect(() => {
    refreshModels();
    const interval = setInterval(refreshModels, 5000);
    return () => clearInterval(interval);
  }, [refreshModels]);

  async function handleStart(id: string) {
    try {
      await api.startModel(id);
    } catch (e: any) {
      addToast(e?.detail?.message || 'Failed to start model', 'error');
    }
    refreshModels();
  }

  async function handleStop(id: string) {
    try {
      await api.stopModel(id);
    } catch { /* ignore */ }
    refreshModels();
  }

  function handleSelectModel(model: ModelInfo) {
    setSelectedModel(model);
  }

  const runningCount = models.filter((m) => m.status === 'running').length;

  return (
    <div className="flex h-screen flex-col bg-gray-50 dark:bg-gray-900 text-gray-900 dark:text-gray-100">
      {/* Header */}
      <header className="flex items-center justify-between border-b border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 px-6 py-3">
        <div className="flex items-center gap-6">
          <h1 className="text-lg font-bold tracking-tight">
            Stack
            <span className="ml-2 text-xs font-normal text-gray-500 dark:text-gray-500">Model Control Plane</span>
          </h1>
          <nav className="flex gap-1">
            {navItems.map((item) => (
              <button
                key={item.key}
                onClick={() => { setView(item.key); setSelectedModel(null); }}
                className={`rounded px-3 py-1.5 text-sm transition-colors ${
                  view === item.key
                    ? 'bg-gray-200 dark:bg-gray-700 text-gray-900 dark:text-white'
                    : 'text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200'
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>
        </div>
        <div className="flex items-center gap-4 text-xs text-gray-500 dark:text-gray-500">
          {status && (
            <span>
              {status.memory.available_gb.toFixed(0)} GB free
            </span>
          )}
          <span>
            <span className={runningCount > 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-gray-400 dark:text-gray-600'}>
              {runningCount} running
            </span>
          </span>
          {(() => {
            const dotStyles: Record<string, { color: string; title: string }> = {
              connected: { color: 'bg-emerald-500 dark:bg-emerald-400', title: 'Connected' },
              connecting: { color: 'bg-amber-500 dark:bg-amber-400 animate-pulse', title: 'Connecting...' },
              disconnected: { color: 'bg-red-500', title: 'Disconnected' },
            };
            const style = dotStyles[connectionState] ?? dotStyles.disconnected;
            return <div className={`h-2 w-2 rounded-full ${style.color}`} title={style.title} />;
          })()}
          <button
            onClick={toggle}
            className="ml-2 rounded px-2 py-1 text-sm text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
            title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          >
            {theme === 'dark' ? '☀' : '☾'}
          </button>
        </div>
      </header>

      {/* Content */}
      <main className="flex-1 overflow-auto p-6 bg-gray-50 dark:bg-gray-900">
        {selectedModel ? (
          <ErrorBoundary>
            <ModelDetail
              model={selectedModel}
              onBack={() => setSelectedModel(null)}
              onRefresh={refreshModels}
            />
          </ErrorBoundary>
        ) : view === 'overview' ? (
          <ErrorBoundary>
            <Overview
              status={status}
              models={models}
              onStart={handleStart}
              onStop={handleStop}
            />
          </ErrorBoundary>
        ) : view === 'catalog' ? (
          <ErrorBoundary>
            <ModelCatalog models={models} onSelect={handleSelectModel} />
          </ErrorBoundary>
        ) : view === 'voice' ? (
          <ErrorBoundary>
            <VoiceStudio
              sttRunning={models.some((m) => m.id === 'whisper-stt' && m.status === 'running')}
              ttsRunning={models.some((m) => m.id === 'f5-tts' && m.status === 'running')}
            />
          </ErrorBoundary>
        ) : view === 'music' ? (
          <ErrorBoundary>
            {manualMode ? (
              <MusicStudio
                aceStepRunning={models.some((m) => m.id === 'ace-step' && m.status === 'running')}
              />
            ) : (
              <MusicWizard
                aceStepRunning={models.some((m) => m.id === 'ace-step' && m.status === 'running')}
                onStart={handleStart}
                onManualMode={() => setManualMode(true)}
              />
            )}
          </ErrorBoundary>
        ) : view === 'chat' ? (
          <ErrorBoundary>
            <ChatView
              llmRunning={models.some((m) => m.id === 'qwen-122b' && m.status === 'running')}
              onStart={handleStart}
            />
          </ErrorBoundary>
        ) : view === 'planner' ? (
          <ErrorBoundary>
            <ResourcePlanner models={models} onRefresh={refreshModels} />
          </ErrorBoundary>
        ) : view === 'help' ? (
          <ErrorBoundary>
            <HelpHub />
          </ErrorBoundary>
        ) : view === 'activity' ? (
          <ErrorBoundary>
            <ActivityView />
          </ErrorBoundary>
        ) : (
          <ErrorBoundary>
            <SystemMonitor status={status} />
          </ErrorBoundary>
        )}
      </main>
      {manualMode && view === 'music' && (
        <button
          onClick={() => setManualMode(false)}
          className="fixed bottom-6 right-6 z-50 rounded-lg bg-violet-600 px-4 py-2 text-sm font-medium text-white shadow-lg hover:bg-violet-500 transition-colors"
        >
          Wizard Mode
        </button>
      )}
    </div>
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <ToastProvider>
        <AppContent />
      </ToastProvider>
    </ThemeProvider>
  );
}
