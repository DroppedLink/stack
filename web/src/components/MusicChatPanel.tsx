import { useState, useRef, useEffect, useCallback } from 'react';
import type { MusicConfigCard } from '../types';

interface Message {
  role: 'user' | 'assistant';
  content: string;
  reasoning?: string;
}

interface Props {
  selectedCard: MusicConfigCard | null;
  language: string;
  onConfigGenerated: (config: MusicConfigCard['config']) => void;
  onConfigUpdated: (config: MusicConfigCard['config']) => void;
}

// NOTE: This uses raw fetch() for SSE streaming with custom CONFIG_REGEX parsing.
// The api.ts request() wrapper doesn't support streaming responses, so this is intentional.
const MUSIC_CHAT_URL = '/api/v1/music/chat';
const CONFIG_REGEX = /<<CONFIG>>\n([\s\S]*?)\n<<END>>/;

export function MusicChatPanel({ selectedCard, language, onConfigGenerated, onConfigUpdated }: Props) {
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
    const updated = [...messages, userMsg];
    setMessages(updated);
    setInput('');
    setStreaming(true);

    const assistantMsg: Message = { role: 'assistant', content: '' };
    setMessages([...updated, assistantMsg]);

    const controller = new AbortController();
    abortRef.current = controller;
    let timedOut = false;
    const timeoutId = setTimeout(() => { timedOut = true; controller.abort(); }, 60_000);

    try {
      const apiMessages = updated.map((m) => ({ role: m.role, content: m.content }));

      const resp = await fetch(MUSIC_CHAT_URL, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          messages: apiMessages,
          language,
          selected_config: selectedCard?.config ?? null,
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
              const msgs = [...prev];
              const last = msgs[msgs.length - 1];
              if (last?.role !== 'assistant') return prev;
              const clone = { ...last };
              if (delta.content) {
                clone.content = (clone.content || '') + delta.content;
              }
              if (delta.reasoning_content) {
                clone.reasoning = (clone.reasoning || '') + delta.reasoning_content;
              }
              if (delta.reasoning) {
                clone.reasoning = (clone.reasoning || '') + delta.reasoning;
              }
              msgs[msgs.length - 1] = clone;
              return msgs;
            });
          } catch {
            // skip malformed chunks
          }
        }
      }

      // After streaming completes, check for CONFIG blocks in the final message
      setMessages((prev) => {
        const msgs = [...prev];
        const last = msgs[msgs.length - 1];
        if (last?.role === 'assistant' && last.content) {
          const match = last.content.match(CONFIG_REGEX);
          if (match) {
            try {
              const config = JSON.parse(match[1]);
              if (selectedCard) {
                onConfigUpdated(config);
              } else {
                onConfigGenerated(config);
              }
              // Strip the config block from display
              const cleaned = { ...last, content: last.content.replace(CONFIG_REGEX, '').trim() };
              msgs[msgs.length - 1] = cleaned;
            } catch {
              // Config parse failed, leave as-is
            }
          }
        }
        return msgs;
      });

    } catch (e: any) {
      if (e instanceof DOMException && e.name === 'AbortError') {
        if (timedOut) {
          setError('Request timed out. Please try again.');
        }
        // Manual abort — just stop silently
      } else {
        setError(e.message || 'Unknown error');
      }
      setMessages((prev) => {
        const updated = [...prev];
        const last = updated[updated.length - 1];
        if (last?.role === 'assistant' && !last.content) {
          updated.pop();
        }
        return updated;
      });
    } finally {
      clearTimeout(timeoutId);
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

  return (
    <div className="flex h-full flex-col">
      {selectedCard && (
        <div className="flex items-center gap-2 border-b border-gray-200 dark:border-gray-800 bg-gray-50 dark:bg-gray-900/50 px-4 py-1.5">
          <span className="text-xs text-violet-600 dark:text-violet-400">Editing:</span>
          <span className="text-xs text-gray-600 dark:text-gray-300 truncate">{selectedCard.config.title || 'Untitled'}</span>
        </div>
      )}

      <div className="flex-1 overflow-y-auto px-4 py-4">
        {messages.length === 0 && (
          <div className="flex h-full items-center justify-center">
            <div className="text-center">
              <p className="text-sm text-gray-400 dark:text-gray-600 mb-2">Describe the song you want to create</p>
              <p className="text-xs text-gray-300 dark:text-gray-700">e.g. "Make a song with Hey Jude lyrics but sounding like Taylor Swift"</p>
            </div>
          </div>
        )}

        <div className="space-y-4">
          {messages.map((msg, i) => (
            <div key={i} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              <div className={`max-w-[85%] rounded-lg px-4 py-2.5 text-sm leading-relaxed ${
                msg.role === 'user' ? 'bg-gray-200 dark:bg-gray-700 text-gray-900 dark:text-gray-100' : 'bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300'
              }`}>
                {msg.role === 'assistant' && msg.reasoning && (
                  <details className="mb-2">
                    <summary className="cursor-pointer text-xs text-gray-400 dark:text-gray-500 hover:text-gray-500 dark:hover:text-gray-400">Thinking...</summary>
                    <pre className="mt-1 whitespace-pre-wrap text-xs text-gray-400 dark:text-gray-500 max-h-64 overflow-y-auto">{msg.reasoning}</pre>
                  </details>
                )}
                <div className="whitespace-pre-wrap">{msg.content}</div>
                {streaming && msg.role === 'assistant' && !msg.content && !msg.reasoning && (
                  <span className="inline-block h-4 w-1 animate-pulse bg-gray-300 dark:bg-gray-400" />
                )}
              </div>
            </div>
          ))}
          <div ref={bottomRef} />
        </div>
      </div>

      {error && (
        <div className="border-t border-gray-200 dark:border-gray-800 bg-red-50 dark:bg-gray-900/50 px-4 py-2">
          <p className="text-xs text-red-600 dark:text-red-400">{error}</p>
        </div>
      )}

      <div className="border-t border-gray-200 dark:border-gray-800 px-4 py-3">
        <div className="flex gap-2">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Describe your song..."
            rows={2}
            className="flex-1 resize-none rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-3 py-2 text-sm text-gray-900 dark:text-gray-200 placeholder-gray-400 dark:placeholder-gray-500 focus:border-gray-300 dark:focus:border-gray-600 focus:outline-none"
            disabled={streaming}
          />
          {streaming ? (
            <button onClick={() => abortRef.current?.abort()} className="rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 transition-colors">Stop</button>
          ) : (
            <button onClick={handleSend} disabled={!input.trim()} className="rounded-lg bg-violet-600 px-4 py-2 text-sm font-medium text-white hover:bg-violet-500 transition-colors disabled:opacity-40 disabled:cursor-not-allowed">Send</button>
          )}
        </div>
      </div>
    </div>
  );
}
