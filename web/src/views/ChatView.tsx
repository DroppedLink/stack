import { useState, useRef, useEffect, useCallback } from 'react';
import { api } from '../api';
import { useToast } from '../components/Toast';
import { Conversation } from '../types';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter';
import { oneDark } from 'react-syntax-highlighter/dist/esm/styles/prism';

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
  const [copiedIndex, setCopiedIndex] = useState<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const streamingMsgRef = useRef<{ conversationId: string; msgIndex: number } | null>(null);
  const conversationIdRef = useRef<string | null>(null);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [showHistory, setShowHistory] = useState(false);

  const scrollToBottom = useCallback(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, []);

  const adjustTextareaHeight = useCallback(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, []);

  function handleCopy(content: string, index: number) {
    navigator.clipboard.writeText(content);
    setCopiedIndex(index);
    setTimeout(() => setCopiedIndex(null), 1500);
  }

  useEffect(() => {
    scrollToBottom();
  }, [messages, scrollToBottom]);

  useEffect(() => {
    api.listConversations('chat').then((convos) => {
      setConversations(convos);
      if (convos.length > 0) loadConversation(convos[0].id);
    }).catch(() => {});
  }, []);

  async function loadConversation(id: string) {
    streamingMsgRef.current = null;
    try {
      const conv = await api.getConversation(id);
      setConversationId(conv.id);
      conversationIdRef.current = conv.id;
      setMessages(
        (conv.messages || []).map((m) => ({
          role: m.role as 'user' | 'assistant',
          content: m.content,
          reasoning: m.reasoning || undefined,
        }))
      );
      setError(null);
      setShowHistory(false);
    } catch {
      addToast('Failed to load conversation', 'error');
    }
  }

  function startNewChat() {
    streamingMsgRef.current = null;
    conversationIdRef.current = null;
    setConversationId(null);
    setMessages([]);
    setInput('');
    setError(null);
  }

  async function handleDeleteConversation(id: string, e: React.MouseEvent) {
    e.stopPropagation();
    try {
      await api.deleteConversation(id);
      setConversations((prev) => prev.filter((c) => c.id !== id));
      if (conversationId === id) startNewChat();
    } catch {
      addToast('Failed to delete conversation', 'error');
    }
  }

  async function handleSend() {
    const text = input.trim();
    if (!text || streaming) return;

    setError(null);
    const userMsg: Message = { role: 'user', content: text };
    const updatedMessages = [...messages, userMsg];
    setMessages(updatedMessages);
    setInput('');
    if (textareaRef.current) textareaRef.current.style.height = 'auto';
    setStreaming(true);

    let currentConvId = conversationId;
    if (!currentConvId) {
      currentConvId = Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
      const title = text.length > 50 ? text.slice(0, 50) + '...' : text;
      try {
        await api.createConversation(currentConvId, title, 'chat');
        setConversationId(currentConvId);
        conversationIdRef.current = currentConvId;
        setConversations((prev) => [
          { id: currentConvId!, title, category: 'chat', created_at: new Date().toISOString(), updated_at: new Date().toISOString() },
          ...prev,
        ]);
      } catch {
        addToast('Failed to create conversation', 'error');
        setStreaming(false);
        return;
      }
    }

    try {
      await api.saveMessage(currentConvId, 'user', text);
    } catch { /* non-fatal */ }

    const assistantMsg: Message = { role: 'assistant', content: '', reasoning: '' };
    setMessages([...updatedMessages, assistantMsg]);
    streamingMsgRef.current = { conversationId: currentConvId, msgIndex: updatedMessages.length };

    const controller = new AbortController();
    abortRef.current = controller;

    let finalContent = '';
    let finalReasoning = '';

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

            if (delta.content) finalContent += delta.content;
            if (delta.reasoning_content) finalReasoning += delta.reasoning_content;

            setMessages((prev) => {
              const ref = streamingMsgRef.current;
              if (!ref || ref.conversationId !== conversationIdRef.current) return prev;
              const updated = [...prev];
              const idx = ref.msgIndex;
              if (idx >= updated.length || updated[idx]?.role !== 'assistant') return prev;
              const clone = { ...updated[idx] };
              if (delta.content) {
                clone.content = (clone.content || '') + delta.content;
              }
              if (delta.reasoning_content) {
                clone.reasoning = (clone.reasoning || '') + delta.reasoning_content;
              }
              updated[idx] = clone;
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
      streamingMsgRef.current = null;
    }

    if (currentConvId && finalContent) {
      try {
        await api.saveMessage(currentConvId, 'assistant', finalContent, finalReasoning || undefined);
        setConversations((prev) =>
          prev.map((c) => c.id === currentConvId ? { ...c, updated_at: new Date().toISOString() } : c)
        );
      } catch { /* non-fatal */ }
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

  return (
    <div className="flex h-full">
      {/* Sidebar */}
      {showHistory && (
        <div className="w-64 shrink-0 border-r border-gray-200 dark:border-gray-800 flex flex-col bg-white dark:bg-gray-900">
          <div className="flex items-center justify-between px-3 py-2 border-b border-gray-200 dark:border-gray-800">
            <span className="text-xs font-semibold text-gray-700 dark:text-gray-300">History</span>
            <button onClick={() => setShowHistory(false)} className="text-gray-400 hover:text-gray-600 dark:hover:text-gray-200 text-xs">Close</button>
          </div>
          <div className="flex-1 overflow-y-auto">
            {conversations.length === 0 && (
              <p className="px-3 py-4 text-xs text-gray-400 dark:text-gray-600">No conversations yet</p>
            )}
            {conversations.map((c) => (
              <div
                key={c.id}
                onClick={() => loadConversation(c.id)}
                className={`flex items-center justify-between px-3 py-2 cursor-pointer hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors ${
                  conversationId === c.id ? 'bg-gray-100 dark:bg-gray-800' : ''
                }`}
              >
                <span className="text-xs text-gray-700 dark:text-gray-300 truncate flex-1">{c.title}</span>
                <button
                  onClick={(e) => handleDeleteConversation(c.id, e)}
                  className="ml-1 shrink-0 text-gray-400 hover:text-red-500 dark:hover:text-red-400 text-[10px]"
                >
                  x
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="flex h-full flex-1 flex-col">
        {/* Toolbar */}
        <div className="flex items-center gap-2 border-b border-gray-200 dark:border-gray-800 px-4 py-2">
          <div className="flex items-center gap-1.5 text-xs">
            {llmRunning ? (
              <>
                <div className="h-2 w-2 rounded-full bg-emerald-400" title="Qwen LLM: Running" />
                <span className="font-medium text-emerald-700 dark:text-emerald-400">Qwen</span>
              </>
            ) : (
              <>
                <div className="h-2 w-2 rounded-full bg-gray-300 dark:bg-gray-600" title="Qwen LLM: Stopped" />
                <span className="font-medium text-gray-400 dark:text-gray-500">Qwen</span>
                <button onClick={() => onStart('qwen-122b')} className="ml-1 rounded bg-blue-600 px-2 py-0.5 text-[10px] font-medium text-white hover:bg-blue-700 transition-colors">Start</button>
              </>
            )}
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
          <div className="ml-auto flex items-center gap-1">
            <button
              onClick={startNewChat}
              className="rounded border border-gray-200 dark:border-gray-700 px-2 py-1 text-[11px] text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors"
            >
              + New Chat
            </button>
            <button
              onClick={() => setShowHistory((v) => !v)}
              className={`rounded border border-gray-200 dark:border-gray-700 px-2 py-1 text-[11px] transition-colors ${
                showHistory
                  ? 'bg-gray-200 dark:bg-gray-700 text-gray-900 dark:text-white'
                  : 'text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-50 dark:hover:bg-gray-800'
              }`}
            >
              History
            </button>
            <button
              onClick={handleSaveAsTemplate}
              className='rounded border border-gray-200 dark:border-gray-700 px-2 py-1 text-[11px] text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors'
            >
              Save as Template
            </button>
          </div>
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
                className={`group flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
              >
                <div
                  className={`relative max-w-[80%] rounded-lg px-4 py-2.5 text-sm leading-relaxed ${
                    msg.role === 'user'
                      ? 'bg-gray-200 dark:bg-gray-700 text-gray-900 dark:text-gray-100'
                      : 'bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300'
                  }`}
                >
                  {msg.role === 'assistant' && msg.content && (
                    <button
                      onClick={() => handleCopy(msg.content, i)}
                      className={`absolute top-2 right-2 flex items-center gap-1 rounded p-1 text-gray-400 transition-opacity hover:text-gray-200 ${
                        copiedIndex === i ? 'opacity-100' : 'opacity-0 group-hover:opacity-60 hover:!opacity-100'
                      }`}
                      title="Copy"
                    >
                      {copiedIndex === i ? (
                        <svg xmlns="http://www.w3.org/2000/svg" className="h-3.5 w-3.5 text-emerald-400" viewBox="0 0 20 20" fill="currentColor">
                          <path fillRule="evenodd" d="M16.707 5.293a1 1 0 010 1.414l-8 8a1 1 0 01-1.414 0l-4-4a1 1 0 011.414-1.414L8 12.586l7.293-7.293a1 1 0 011.414 0z" clipRule="evenodd" />
                        </svg>
                      ) : (
                        <svg xmlns="http://www.w3.org/2000/svg" className="h-3.5 w-3.5" viewBox="0 0 20 20" fill="currentColor">
                          <path d="M8 3a1 1 0 011-1h2a1 1 0 110 2H9a1 1 0 01-1-1z" />
                          <path d="M6 3a2 2 0 00-2 2v11a2 2 0 002 2h8a2 2 0 002-2V5a2 2 0 00-2-2 3 3 0 01-3 3H9a3 3 0 01-3-3z" />
                        </svg>
                      )}
                      {copiedIndex === i && <span className="text-[10px] text-emerald-400">Copied!</span>}
                    </button>
                  )}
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
                  {msg.role === 'assistant' ? (
                    <div className="prose prose-sm prose-invert max-w-none dark:prose-invert [&_pre]:!my-0">
                      {msg.content ? (
                        <Markdown
                          remarkPlugins={[remarkGfm]}
                          components={{
                            code({ className, children, ...props }) {
                              const match = /language-(\w+)/.exec(className || '');
                              const codeString = String(children).replace(/\n$/, '');
                              if (match) {
                                return (
                                  <SyntaxHighlighter
                                    style={oneDark}
                                    language={match[1]}
                                    PreTag="div"
                                    customStyle={{
                                      borderRadius: '0.5rem',
                                      padding: '1rem',
                                      fontSize: '0.8125rem',
                                    }}
                                  >
                                    {codeString}
                                  </SyntaxHighlighter>
                                );
                              }
                              return (
                                <code className="rounded bg-gray-200/50 dark:bg-gray-700/50 px-1.5 py-0.5 text-xs" {...props}>
                                  {children}
                                </code>
                              );
                            },
                            p({ children }) {
                              return <p className="mb-2 last:mb-0">{children}</p>;
                            },
                            a({ children, href }) {
                              return (
                                <a href={href} target="_blank" rel="noopener noreferrer" className="text-blue-500 hover:text-blue-400 underline">
                                  {children}
                                </a>
                              );
                            },
                            ul({ children }) {
                              return <ul className="mb-2 list-disc pl-5">{children}</ul>;
                            },
                            ol({ children }) {
                              return <ol className="mb-2 list-decimal pl-5">{children}</ol>;
                            },
                            table({ children }) {
                              return (
                                <div className="mb-2 overflow-x-auto">
                                  <table className="min-w-full border-collapse border border-gray-300 dark:border-gray-600">{children}</table>
                                </div>
                              );
                            },
                            th({ children }) {
                              return <th className="border border-gray-300 dark:border-gray-600 px-2 py-1 bg-gray-200 dark:bg-gray-700 text-left">{children}</th>;
                            },
                            td({ children }) {
                              return <td className="border border-gray-300 dark:border-gray-600 px-2 py-1">{children}</td>;
                            },
                          }}
                        >
                          {msg.content}
                        </Markdown>
                      ) : streaming && !msg.reasoning ? (
                        <span className="inline-block h-4 w-1 animate-pulse bg-gray-300 dark:bg-gray-400" />
                      ) : null}
                    </div>
                  ) : (
                    <div className="whitespace-pre-wrap">{msg.content}</div>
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
              ref={textareaRef}
              value={input}
              onChange={(e) => {
                setInput(e.target.value);
                adjustTextareaHeight();
              }}
              onKeyDown={handleKeyDown}
              placeholder={llmRunning ? 'Type a message...' : 'Start Qwen to chat...'}
              rows={1}
              className="flex-1 resize-none rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-3 py-2 text-sm text-gray-900 dark:text-gray-200 placeholder-gray-400 dark:placeholder-gray-500 focus:border-gray-300 dark:focus:border-gray-600 focus:outline-none disabled:opacity-50 disabled:cursor-not-allowed"
              disabled={streaming || !llmRunning}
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
                disabled={!input.trim() || !llmRunning}
                className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
              >
                Send
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
