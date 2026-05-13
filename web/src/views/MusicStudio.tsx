import { useState, useEffect, useCallback } from 'react';
import { api } from '../api';

interface Props {
  aceStepRunning: boolean;
}

const GRADIO_PORT = 7860;

interface HealthStatus {
  status: string;
  gradio_alive: boolean;
  model_loaded: boolean;
  gradio_port?: number;
  init_error?: string | null;
}

function isSecureContext(): boolean {
  return window.isSecureContext;
}

export function MusicStudio({ aceStepRunning }: Props) {
  const [starting, setStarting] = useState(false);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  const pollHealth = useCallback(async () => {
    if (!aceStepRunning) {
      setHealth(null);
      setHealthError(null);
      return;
    }
    try {
      const resp = await fetch('/api/v1/services/ace-step/health');
      if (resp.ok) {
        const data = await resp.json();
        setHealth(data);
        setHealthError(null);
      } else {
        setHealthError('Health check failed');
      }
    } catch {
      setHealthError('Cannot reach runner');
    }
  }, [aceStepRunning]);

  useEffect(() => {
    if (!aceStepRunning) return;
    pollHealth();
    const interval = setInterval(pollHealth, 5000);
    return () => clearInterval(interval);
  }, [aceStepRunning, pollHealth]);

  async function handleStart() {
    setStarting(true);
    try {
      await api.startModel('ace-step');
    } catch (e: any) {
      alert(e?.detail?.message || 'Failed to start ACE-Step');
    }
    setStarting(false);
  }

  async function handleRetryInit() {
    try {
      const resp = await fetch('/api/v1/services/ace-step/health');
      if (resp.ok) {
        const endpoint = (await resp.json()).gradio_port;
        if (endpoint) {
          await fetch(`/api/v1/proxy/ace-step/init`, { method: 'POST' }).catch(() => {});
        }
      }
    } catch {
      // ignore
    }
    pollHealth();
  }

  if (!aceStepRunning) {
    return (
      <div className="flex flex-col items-center justify-center gap-6 py-20">
        <div className="text-6xl">🎵</div>
        <h2 className="text-xl font-semibold">ACE-Step Music Generation</h2>
        <p className="max-w-md text-center text-sm text-gray-400">
          Generate music from text prompts, create covers, separate tracks, and more.
          Requires ~13GB VRAM.
        </p>
        <button
          onClick={handleStart}
          disabled={starting}
          className="rounded-lg bg-violet-600 px-6 py-2.5 text-sm font-medium text-white transition-colors hover:bg-violet-500 disabled:opacity-50"
        >
          {starting ? 'Starting...' : 'Start ACE-Step'}
        </button>
      </div>
    );
  }

  const modelLoaded = health?.model_loaded === true;
  const initError = health?.init_error;
  const secure = isSecureContext();

  // Use the same hostname and protocol as the parent page.
  // When accessed via Tailscale Serve (HTTPS), this becomes
  // https://spark01.badger-eel.ts.net:7860 — a secure context
  // that allows microphone access. When accessed locally,
  // localhost is always treated as secure.
  const gradioUrl = `${window.location.protocol}//${window.location.hostname}:${GRADIO_PORT}`;

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-gray-800 px-4 py-2">
        <div className="flex items-center gap-3">
          <span className={`inline-block h-2 w-2 rounded-full ${modelLoaded ? 'bg-green-500' : 'bg-yellow-500 animate-pulse'}`} />
          <span className="text-xs text-gray-500">
            {modelLoaded
              ? 'Model loaded — ready to generate'
              : initError
                ? `Init failed: ${initError}`
                : 'Loading model into GPU...'}
          </span>
        </div>
        <div className="flex items-center gap-3">
          {!secure && (
            <span className="text-xs text-yellow-500">
              Mic requires HTTPS — use Tailscale Serve or access via localhost
            </span>
          )}
          {initError && !modelLoaded && (
            <button
              onClick={handleRetryInit}
              className="rounded bg-red-900/40 px-2 py-0.5 text-xs text-red-300 hover:bg-red-900/60"
            >
              Retry Init
            </button>
          )}
          <a
            href={gradioUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="text-xs text-violet-400 hover:text-violet-300"
          >
            Open in new tab
          </a>
        </div>
      </div>
      <iframe
        src={gradioUrl}
        className="flex-1 border-0"
        title="ACE-Step Music Generation"
        allow="microphone; camera"
      />
    </div>
  );
}
