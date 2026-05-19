import { useEffect, useRef, useState, useCallback } from 'react';
import type { SystemStatus } from './types';
import { request } from './api';

export type ConnectionState = 'connecting' | 'connected' | 'disconnected';

const INITIAL_DELAY_MS = 1000;
const MAX_DELAY_MS = 30000;

export function useWebSocket(url: string) {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [connectionState, setConnectionState] = useState<ConnectionState>('connecting');
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimer = useRef<ReturnType<typeof setTimeout>>();
  const delayRef = useRef(INITIAL_DELAY_MS);
  const mountedRef = useRef(true);

  const connect = useCallback(() => {
    if (!mountedRef.current) return;

    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = url.startsWith('/') ? `${protocol}//${window.location.host}${url}` : url;
    const ws = new WebSocket(wsUrl);

    setConnectionState('connecting');

    ws.onopen = () => {
      if (!mountedRef.current) return;
      delayRef.current = INITIAL_DELAY_MS;
      setConnectionState('connected');
    };

    ws.onclose = () => {
      if (!mountedRef.current) return;
      setConnectionState('disconnected');
      const delay = delayRef.current;
      delayRef.current = Math.min(delay * 2, MAX_DELAY_MS);
      reconnectTimer.current = setTimeout(connect, delay);
    };

    ws.onerror = (event) => {
      console.error('[WebSocket] error:', event);
      ws.close();
    };

    ws.onmessage = (e) => {
      try {
        setStatus(JSON.parse(e.data));
      } catch { /* ignore parse errors */ }
    };

    wsRef.current = ws;
  }, [url]);

  useEffect(() => {
    mountedRef.current = true;
    connect();
    return () => {
      mountedRef.current = false;
      clearTimeout(reconnectTimer.current);
      wsRef.current?.close();
    };
  }, [connect]);

  return { status, connectionState };
}

export interface HealthStatus {
  status: string;
  gradio_alive: boolean;
  model_loaded: boolean;
  gradio_port?: number;
  init_error?: string | null;
}

const healthCache = { data: null as HealthStatus | null, timestamp: 0 };

export function useKeyboardShortcuts(shortcuts: Record<string, () => void>) {
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      const t = e.target as HTMLElement;
      if (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable) {
        if (e.key === 'Escape') t.blur();
        return;
      }
      const handler = shortcuts[e.key];
      if (handler) { e.preventDefault(); handler(); }
    }
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [shortcuts]);
}

export function useHealthPoll(serviceId: string, intervalMs = 5000) {
  const [health, setHealth] = useState<HealthStatus | null>(healthCache.data);

  useEffect(() => {
    let cancelled = false;

    const fetchHealth = async () => {
      const now = Date.now();
      if (healthCache.data && now - healthCache.timestamp < 3000) {
        if (!cancelled) setHealth(healthCache.data);
        return;
      }
      try {
        const data = await request<HealthStatus>(`/services/${serviceId}/health`);
        healthCache.data = data;
        healthCache.timestamp = Date.now();
        if (!cancelled) setHealth(data);
      } catch {
        if (!cancelled) setHealth(null);
      }
    };

    fetchHealth();
    const id = setInterval(fetchHealth, intervalMs);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [serviceId, intervalMs]);

  return health;
}
