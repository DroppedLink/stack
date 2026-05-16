import { useState, useRef, useEffect, useCallback } from 'react';
import { api } from '../api';
import { useToast } from '../components/Toast';

type Mode = 'thinking' | 'fast';

interface Message {
  role: 'user' | 'assistant';
  content: string;
  reasoning?: string;
}

interface Props {
  llmRunning: boolean;
  onStart: (id: string) => void;
  applyTemplate?: { category: string; config: Record<string, unknown> } | null;
  onTemplateApplied?: () => void;
}

const MODEL_NAME = 'Intel/Qwen3.5-122B-A10B-int4-AutoRound';
const BASE_URL = '/api/v1/llm';

function getEndpoint(mode: Mode): string {
  return mode === 'thinking'
    ? `${BASE_URL}/v1/thinking/chat/completions`
    : `${BASE_URL}/v1/fast/chat/completions`;
}

export function ChatView({ llmRunning, onStart, applyTemplate, onTemplateApplied }: Props) {
  const [mode, setMode] = useState<Mode>('thinking');
  const { addToast } = useToast();

  useEffect(() => {
    if (applyTemplate?.category === 'chat' && applyTemplate.config) {
      const cfg = applyTemplate.config as { mode?: string };
      if (cfg.mode === 'thinking' || cfg.mode === 'fast') setMode(cfg.mode as Mode);
      onTemplateApplied?.();
    }
  }, [applyTemplate]);

  async function handleSaveAsTemplate() {
    const name = window.prompt('Template name:');
    if (!name?.trim()) return;
    try {
      await api.createTemplate({ name: name.trim(), category: 'chat', config: JSON.stringify({ mode }) });
      addToast('Template saved', 'success');
    } catch { addToast('Failed to save template', 'error'); }
  }
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  const scrollToBottom = useCallback(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, []);

  useEffect(() => {
    scrollToBottom();
  }, [messages, scrollToBottom]);

  async function handleSend() {
    const text = input.trim();
    if (!text || streaming) return;

    setError(null);
    const userMsg: Message = { role: 'user', content: text };
    const updatedMessages = [...messages, userMsg];
    setMessages(updatedMessages);
    setInput('');
    setStreaming(true);

    const assistantMsg: Message = { role: 'assistant', content: '', reasoning: '' };
    setMessages([...updatedMessages, assistantMsg]);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const apiMessages = updatedMessages.map((m) => ({
        role: m.role,
        content: m.content,
      }));

      const resp = await fetch(getEndpoint(mode), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          model: MODEL_NAME,
          messages: apiMessages,
          stream: true,
        }),
        signal: controller.signal,
      });

      if (!resp.ok) {
        const body = await resp.text().catch(() => '');
        throw new Error(`Server returned ${resp.status}: ${body.slice(0, 200)}`);
      }

      const reader = resp.body?.getReader();
      if (!reader) throw new Error('No response body');

      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';

        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed || !trimmed.startsWith('data: ')) continue;

          const payload = trimmed.slice(6);
          if (payload === '[DONE]') continue;

          try {
            const parsed = JSON.parse(payload);
            const delta = parsed.choices?.[0]?.delta;
            if (!delta) continue;

            setMessages((prev) => {
              const updated = [...prev];
              const last = updated[updated.length - 1];
              if (last?.role !== 'assistant') return prev;

              const clone = { ...last };
              if (delta.content) {
                clone.content = (clone.content || '') + delta.content;
              }
              if (delta.reasoning_content) {
                clone.reasoning = (clone.reasoning || '') + delta.reasoning_content;
              }
              updated[updated.length - 1] = clone;
              return updated;
            });
          } catch {
            // skip malformed JSON chunks
          }
        }
      }
    } catch (e: any) {
      if (e.name === 'AbortError') return;
      const msg = e.message || 'Unknown error';
      setError(msg);
      setMessages((prev) => {
        const updated = [...prev];
        const last = updated[updated.length - 1];
        if (last?.role === 'assistant' && !last.content) {
          updated.pop();
        }
        return updated;
      });
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  }

  function handleStop() {
    abortRef.current?.abort();
  }

  // Not running state
  if (!llmRunning) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-4">
        <p className="text-gray-400 dark:text-gray-400">Qwen 3.5 122B is not running</p>
        <button
          onClick={() => onStart('qwen-122b')}
          className="rounded bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 transition-colors"
        >
          Start Model
        </button>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      {/* Toolbar */}
      <div className="flex items-center gap-2 border-b border-gray-200 dark:border-gray-800 px-4 py-2">
        <div className="flex items-center gap-1.5 text-xs">
          <div className="h-2 w-2 rounded-full bg-emerald-400" title="Qwen LLM: Running" />
          <span className="font-medium text-emerald-700 dark:text-emerald-400">Qwen</span>
        </div>
        <span className="text-xs text-gray-300 dark:text-gray-600">|</span>
        <span className="text-xs text-gray-400 dark:text-gray-500">Mode:</span>
        <button
          onClick={() => setMode('thinking')}
          className={`rounded px-3 py-1 text-xs transition-colors ${
            mode === 'thinking'
              ? 'bg-gray-200 dark:bg-gray-700 text-gray-900 dark:text-white'
              : 'text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200'
          }`}
        >
          Thinking
        </button>
        <button
          onClick={() => setMode('fast')}
          className={`rounded px-3 py-1 text-xs transition-colors ${
            mode === 'fast'
              ? 'bg-gray-200 dark:bg-gray-700 text-gray-900 dark:text-white'
              : 'text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200'
          }`}
        >
          Fast
        </button>
        <button
          onClick={handleSaveAsTemplate}
          className='ml-auto rounded border border-gray-200 dark:border-gray-700 px-2 py-1 text-[11px] text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors'
        >
          Save as Template
        </button>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-4 py-4">
        {messages.length === 0 && (
          <div className="flex h-full items-center justify-center">
            <p className="text-sm text-gray-400 dark:text-gray-600">
              Send a message to start a conversation with Qwen 3.5 122B
            </p>
          </div>
        )}

        <div className="mx-auto max-w-3xl space-y-4">
          {messages.map((msg, i) => (
            <div
              key={i}
              className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
            >
              <div
                className={`max-w-[80%] rounded-lg px-4 py-2.5 text-sm leading-relaxed ${
                  msg.role === 'user'
                    ? 'bg-gray-200 dark:bg-gray-700 text-gray-900 dark:text-gray-100'
                    : 'bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300'
                }`}
              >
                {/* Thinking/reasoning block */}
                {msg.role === 'assistant' && msg.reasoning && (
                  <details className="mb-2">
                    <summary className="cursor-pointer text-xs text-gray-400 dark:text-gray-500 hover:text-gray-500 dark:hover:text-gray-400">
                      Thinking...
                    </summary>
                    <pre className="mt-1 whitespace-pre-wrap text-xs text-gray-400 dark:text-gray-500 max-h-64 overflow-y-auto">
                      {msg.reasoning}
                    </pre>
                  </details>
                )}
                {/* Content */}
                <div className="whitespace-pre-wrap">{msg.content || (streaming && msg.role === 'assistant' ? '' : '')}</div>
                {streaming && msg.role === 'assistant' && !msg.content && !msg.reasoning && (
                  <span className="inline-block h-4 w-1 animate-pulse bg-gray-300 dark:bg-gray-400" />
                )}
              </div>
            </div>
          ))}
          <div ref={bottomRef} />
        </div>
      </div>

      {/* Error */}
      {error && (
        <div className="border-t border-gray-200 dark:border-gray-800 bg-red-50 dark:bg-gray-900/50 px-4 py-2">
          <p className="text-xs text-red-600 dark:text-red-400">{error}</p>
        </div>
      )}

      {/* Input */}
      <div className="border-t border-gray-200 dark:border-gray-800 px-4 py-3">
        <div className="mx-auto flex max-w-3xl gap-2">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Type a message..."
            rows={1}
            className="flex-1 resize-none rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-3 py-2 text-sm text-gray-900 dark:text-gray-200 placeholder-gray-400 dark:placeholder-gray-500 focus:border-gray-300 dark:focus:border-gray-600 focus:outline-none"
            disabled={streaming}
          />
          {streaming ? (
            <button
              onClick={handleStop}
              className="rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 transition-colors"
            >
              Stop
            </button>
          ) : (
            <button
              onClick={handleSend}
              disabled={!input.trim()}
              className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
            >
              Send
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
