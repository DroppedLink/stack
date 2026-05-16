import { useEffect, useRef, useState, useCallback } from 'react';
import type { SystemStatus } from './types';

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

    ws.onerror = () => ws.close();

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
