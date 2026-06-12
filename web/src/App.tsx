import { useState, useEffect, useCallback, lazy, Suspense } from 'react';
import { ModelInfo, ImageConfig } from './types';
import { api } from './api';
import { useWebSocket, useKeyboardShortcuts } from './hooks';
import { ToastProvider, useToast } from './components/Toast';
import { ErrorBoundary } from './components/ErrorBoundary';
import { ThemeProvider, useTheme } from './components/ThemeProvider';

const Overview = lazy(() => import('./views/Overview').then(m => ({ default: m.Overview })));
const ModelCatalog = lazy(() => import('./views/ModelCatalog').then(m => ({ default: m.ModelCatalog })));
const ModelDetail = lazy(() => import('./views/ModelDetail').then(m => ({ default: m.ModelDetail })));
const ResourcePlanner = lazy(() => import('./views/ResourcePlanner').then(m => ({ default: m.ResourcePlanner })));
const SystemMonitor = lazy(() => import('./views/SystemMonitor').then(m => ({ default: m.SystemMonitor })));
const VoiceStudio = lazy(() => import('./views/VoiceStudio').then(m => ({ default: m.VoiceStudio })));
const MusicStudio = lazy(() => import('./views/MusicStudio').then(m => ({ default: m.MusicStudio })));
const MusicWizard = lazy(() => import('./views/MusicWizard').then(m => ({ default: m.MusicWizard })));
const ImageStudio = lazy(() => import('./views/ImageStudio').then(m => ({ default: m.ImageStudio })));
const ImageWizard = lazy(() => import('./views/ImageWizard').then(m => ({ default: m.ImageWizard })));
const HelpHub = lazy(() => import('./views/HelpHub').then(m => ({ default: m.HelpHub })));
const ChatView = lazy(() => import('./views/ChatView').then(m => ({ default: m.ChatView })));
const VoiceChatView = lazy(() => import('./views/VoiceChatView').then(m => ({ default: m.VoiceChatView })));
const ActivityView = lazy(() => import('./views/ActivityView').then(m => ({ default: m.ActivityView })));
const TemplatesView = lazy(() => import('./views/TemplatesView').then(m => ({ default: m.TemplatesView })));
const SettingsView = lazy(() => import('./views/SettingsView').then(m => ({ default: m.SettingsView })));

type View = 'overview' | 'catalog' | 'voice' | 'music' | 'image' | 'chat' | 'voicechat' | 'planner' | 'monitor' | 'help' | 'activity' | 'library' | 'settings';

const navItems: { key: View; label: string }[] = [
  { key: 'overview', label: 'Overview' },
  { key: 'catalog', label: 'Models' },
  { key: 'voice', label: 'Voice' },
  { key: 'music', label: 'Music' },
  { key: 'image', label: 'Image' },
  { key: 'chat', label: 'Chat' },
  { key: 'voicechat', label: 'Voice Chat' },
  { key: 'planner', label: 'Planner' },
  { key: 'monitor', label: 'Monitor' },
  { key: 'activity', label: 'Activity' },
  { key: 'library', label: '★ Library' },
  { key: 'settings', label: 'Settings' },
  { key: 'help', label: 'Help' },
];

function AppContent() {
  const [view, setView] = useState<View>('overview');
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [modelsLoading, setModelsLoading] = useState(true);
  const [selectedModel, setSelectedModel] = useState<ModelInfo | null>(null);
  const [manualMode, setManualMode] = useState(false);
  const [imageManualMode, setImageManualMode] = useState(false);
  const [imageStudioInitialConfig, setImageStudioInitialConfig] = useState<ImageConfig | null>(null);
  const [applyTemplate, setApplyTemplate] = useState<{category: string; config: Record<string, unknown>} | null>(null);
  const [showShortcuts, setShowShortcuts] = useState(false);
  const { status, connectionState } = useWebSocket('/ws');
  const { addToast } = useToast();
  const { theme, toggle } = useTheme();

  const viewKeys: Record<string, View> = { '1': 'overview', '2': 'catalog', '3': 'chat', '4': 'voice', '5': 'music', '6': 'image', '7': 'planner', '8': 'monitor', '9': 'help', '0': 'library', 'v': 'voicechat', 's': 'settings', 'a': 'activity' };
  const keyLabels: Record<View, string> = { overview: '1', catalog: '2', chat: '3', voice: '4', music: '5', image: '6', planner: '7', monitor: '8', library: '0', voicechat: 'v', settings: 's', help: '9', activity: 'a' };

  const shortcuts = useCallback(() => ({
    ...Object.fromEntries(Object.entries(viewKeys).map(([k, v]) => [k, () => { setView(v); setSelectedModel(null); setManualMode(false); }])),
    '?': () => setShowShortcuts(true),
    Escape: () => setShowShortcuts(false),
  }), []);

  useKeyboardShortcuts(shortcuts());

  const refreshModels = useCallback(async () => {
    try {
      const list = await api.listModels();
      setModels(list);
    } catch { /* ignore */ }
    setModelsLoading(false);
  }, []);

  // Initial fetch — subsequent updates come via WebSocket
  useEffect(() => {
    refreshModels();
  }, [refreshModels]);

  // Drive model list from WebSocket broadcasts
  useEffect(() => {
    if (status?.models) {
      setModels(status.models as ModelInfo[]);
      setModelsLoading(false);
    }
  }, [status]);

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

  function handleUseTemplate(category: string, config: Record<string, unknown>) {
    setApplyTemplate({ category, config });
    setView(category as View);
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
                <span className="ml-1 text-[10px] text-gray-400 dark:text-gray-500 font-mono">{keyLabels[item.key]}</span>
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
        <Suspense fallback={<div className="flex items-center justify-center h-full text-gray-400 text-sm">Loading…</div>}>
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
            <ModelCatalog models={models} onSelect={handleSelectModel} loading={modelsLoading} />
          </ErrorBoundary>
        ) : view === 'voice' ? (
          <ErrorBoundary>
            <VoiceStudio
              sttRunning={models.some((m) => m.id === 'whisper-stt' && m.status === 'running')}
              ttsRunning={models.some((m) => m.id === 'f5-tts' && m.status === 'running')}
              applyTemplate={view === 'voice' ? applyTemplate : null}
              onTemplateApplied={() => setApplyTemplate(null)}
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
                applyTemplate={view === 'music' ? applyTemplate : null}
                onTemplateApplied={() => setApplyTemplate(null)}
              />
            )}
          </ErrorBoundary>
        ) : view === 'image' ? (
          <ErrorBoundary>
            {imageManualMode ? (
              <ImageStudio
                imageModelRunning={models.some((m) => m.type === 'image_gen' && m.status === 'running')}
                imageModelId={models.find((m) => m.type === 'image_gen' && m.status === 'running')?.id ?? ''}
                onStart={handleStart}
                initialConfig={imageStudioInitialConfig}
                onConfigConsumed={() => setImageStudioInitialConfig(null)}
              />
            ) : (
              <ImageWizard
                imageModelRunning={models.some((m) => m.type === 'image_gen' && m.status === 'running')}
                imageModelId={models.find((m) => m.type === 'image_gen' && m.status === 'running')?.id ?? ''}
                imageModelName={models.find((m) => m.type === 'image_gen' && m.status === 'running')?.name ?? ''}
                onStart={handleStart}
                onAdvancedMode={(config) => { setImageStudioInitialConfig(config); setImageManualMode(true); }}
                applyTemplate={view === 'image' ? applyTemplate : null}
                onTemplateApplied={() => setApplyTemplate(null)}
              />
            )}
          </ErrorBoundary>
        ) : view === 'chat' ? (
          <ErrorBoundary>
            <ChatView
              llmRunning={models.some((m) => m.id === 'qwen-122b' && m.status === 'running')}
              onStart={handleStart}
              applyTemplate={view === 'chat' ? applyTemplate : null}
              onTemplateApplied={() => setApplyTemplate(null)}
            />
          </ErrorBoundary>
        ) : view === 'voicechat' ? (
          <ErrorBoundary>
            <VoiceChatView models={models} onStart={handleStart} />
          </ErrorBoundary>
        ) : view === 'planner' ? (
          <ErrorBoundary>
            <ResourcePlanner models={models} onRefresh={refreshModels} />
          </ErrorBoundary>
        ) : view === 'library' ? (
          <ErrorBoundary>
            <TemplatesView onUseTemplate={handleUseTemplate} />
          </ErrorBoundary>
        ) : view === 'help' ? (
          <ErrorBoundary>
            <HelpHub />
          </ErrorBoundary>
        ) : view === 'activity' ? (
          <ErrorBoundary>
            <ActivityView />
          </ErrorBoundary>
        ) : view === 'settings' ? (
          <ErrorBoundary>
            <SettingsView />
          </ErrorBoundary>
        ) : (
          <ErrorBoundary>
            <SystemMonitor status={status} />
          </ErrorBoundary>
        )}
        </Suspense>
      </main>
      {manualMode && view === 'music' && (
        <button
          onClick={() => setManualMode(false)}
          className="fixed bottom-6 right-6 z-50 rounded-lg bg-violet-600 px-4 py-2 text-sm font-medium text-white shadow-lg hover:bg-violet-500 transition-colors"
        >
          Wizard Mode
        </button>
      )}
      {imageManualMode && view === 'image' && (
        <button
          onClick={() => setImageManualMode(false)}
          className="fixed bottom-6 right-6 z-50 rounded-lg bg-pink-600 px-4 py-2 text-sm font-medium text-white shadow-lg hover:bg-pink-500 transition-colors"
        >
          Wizard Mode
        </button>
      )}

      {showShortcuts && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50" onClick={() => setShowShortcuts(false)}>
          <div className="mx-4 w-full max-w-sm rounded-xl bg-white dark:bg-gray-800 p-6 shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <h2 className="text-lg font-bold mb-4 text-gray-900 dark:text-white">Keyboard Shortcuts</h2>
            <div className="space-y-2 text-sm">
              {Object.entries(viewKeys).map(([key, v]) => (
                <div key={key} className="flex justify-between">
                  <span className="font-mono bg-gray-100 dark:bg-gray-700 px-2 py-0.5 rounded text-gray-700 dark:text-gray-300">{key}</span>
                  <span className="text-gray-600 dark:text-gray-400">{navItems.find(n => n.key === v)?.label}</span>
                </div>
              ))}
              <div className="flex justify-between pt-2 border-t border-gray-200 dark:border-gray-700">
                <span className="font-mono bg-gray-100 dark:bg-gray-700 px-2 py-0.5 rounded text-gray-700 dark:text-gray-300">?</span>
                <span className="text-gray-600 dark:text-gray-400">Show this help</span>
              </div>
              <div className="flex justify-between">
                <span className="font-mono bg-gray-100 dark:bg-gray-700 px-2 py-0.5 rounded text-gray-700 dark:text-gray-300">Esc</span>
                <span className="text-gray-600 dark:text-gray-400">Close overlay</span>
              </div>
            </div>
            <button onClick={() => setShowShortcuts(false)} className="mt-4 w-full rounded-lg bg-gray-100 dark:bg-gray-700 py-2 text-sm font-medium text-gray-700 dark:text-gray-300 hover:bg-gray-200 dark:hover:bg-gray-600 transition-colors">Close</button>
          </div>
        </div>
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
