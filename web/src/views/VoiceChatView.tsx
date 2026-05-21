import { useState, useRef, useEffect, useCallback } from 'react';
import { api } from '../api';
import { ModelInfo, Conversation } from '../types';
import { useToast } from '../components/Toast';
import { ServiceStatusLights } from '../components/ServiceStatusLights';
import { ConfirmDialog } from '../components/ConfirmDialog';

interface VoiceMessage {
  role: 'user' | 'assistant';
  text: string;
  audioUrl?: string;
}

interface Props {
  models: ModelInfo[];
  onStart: (id: string) => void;
}

export function VoiceChatView({ models, onStart }: Props) {
  const requiredServices = [
    { id: 'whisper-stt', label: 'Whisper' },
    { id: 'qwen-122b', label: 'Qwen LLM' },
    { id: 'f5-tts', label: 'F5-TTS' },
  ];
  const allRunning = requiredServices.every((s) => models.some((m) => m.id === s.id && m.status === 'running'));
  const [recording, setRecording] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [messages, setMessages] = useState<VoiceMessage[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [playingIdx, setPlayingIdx] = useState<number | null>(null);
  const [showClearConfirm, setShowClearConfirm] = useState(false);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const bottomRef = useRef<HTMLDivElement>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const { addToast } = useToast();
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [showHistory, setShowHistory] = useState(false);

  const scrollToBottom = useCallback(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, []);

  useEffect(() => { scrollToBottom(); }, [messages, scrollToBottom]);

  // Cleanup audio blob URLs when messages change
  useEffect(() => {
    const currentUrls = messages
      .map(m => m.audioUrl)
      .filter((url): url is string => !!url);
    return () => {
      currentUrls.forEach(url => URL.revokeObjectURL(url));
    };
  }, [messages]);

  useEffect(() => {
    api.listConversations('voicechat').then((convos) => {
      setConversations(convos);
      if (convos.length > 0) loadConversation(convos[0].id);
    }).catch(() => {});
  }, []);

  function playAudio(url: string, idx: number) {
    if (audioRef.current) { audioRef.current.pause(); audioRef.current = null; }
    const a = new Audio(url);
    audioRef.current = a;
    setPlayingIdx(idx);
    a.onended = () => setPlayingIdx(null);
    a.play().catch(() => setPlayingIdx(null));
  }

  async function loadConversation(id: string) {
    try {
      const conv = await api.getConversation(id);
      setConversationId(conv.id);
      setMessages(
        (conv.messages || []).map((m) => ({
          role: m.role as 'user' | 'assistant',
          text: m.content,
          audioUrl: m.audio_url || undefined,
        }))
      );
      setError(null);
      setShowHistory(false);
    } catch {
      addToast('Failed to load conversation', 'error');
    }
  }

  function startNewChat() {
    messages.forEach((m) => { if (m.audioUrl) URL.revokeObjectURL(m.audioUrl); });
    setConversationId(null);
    setMessages([]);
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

  async function startRecording() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? 'audio/webm;codecs=opus' : 'audio/webm';
      const recorder = new MediaRecorder(stream, { mimeType });
      chunksRef.current = [];
      recorder.ondataavailable = (e) => chunksRef.current.push(e.data);
      recorder.start();
      mediaRecorderRef.current = recorder;
      setRecording(true);
      setError(null);
    } catch (e: any) {
      addToast(e.name === 'NotAllowedError' ? 'Microphone permission denied' : 'Could not access microphone', 'error');
    }
  }

  function stopRecording(): Promise<Blob> {
    return new Promise((resolve) => {
      const recorder = mediaRecorderRef.current!;
      recorder.onstop = () => {
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType });
        recorder.stream.getTracks().forEach((t) => t.stop());
        setRecording(false);
        resolve(blob);
      };
      recorder.stop();
    });
  }

  async function handleConversation(audioBlob: Blob) {
    setProcessing(true);
    setError(null);
    const formData = new FormData();
    formData.append('audio', audioBlob, 'recording.webm');
    const history = messages.map((m) => ({ role: m.role, content: m.text }));
    formData.append('history', JSON.stringify(history));

    try {
      const result = await api.voiceConversation(formData);

      // Build audio URL only if audio_base64 is present
      let audioUrl: string | undefined;
      if (result.audio_base64) {
        const audioBytes = atob(result.audio_base64);
        const audioArray = new Uint8Array(audioBytes.length);
        for (let i = 0; i < audioBytes.length; i++) audioArray[i] = audioBytes.charCodeAt(i);
        const respBlob = new Blob([audioArray], { type: `audio/${result.audio_format || 'wav'}` });
        audioUrl = URL.createObjectURL(respBlob);
      }

      let currentConvId = conversationId;
      if (!currentConvId) {
        currentConvId = Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
        const title = result.transcription.length > 50 ? result.transcription.slice(0, 50) + '...' : result.transcription;
        try {
          await api.createConversation(currentConvId, title, 'voicechat');
          setConversationId(currentConvId);
          setConversations((prev) => [
            { id: currentConvId!, title, category: 'voicechat', created_at: new Date().toISOString(), updated_at: new Date().toISOString() },
            ...prev,
          ]);
        } catch {
          addToast('Failed to create conversation', 'error');
        }
      }

      if (currentConvId) {
        try {
          await api.saveMessage(currentConvId, 'user', result.transcription);
          if (result.response) {
            await api.saveMessage(currentConvId, 'assistant', result.response, undefined, audioUrl);
          }
          setConversations((prev) =>
            prev.map((c) => c.id === currentConvId ? { ...c, updated_at: new Date().toISOString() } : c)
          );
        } catch { /* non-fatal */ }
      }

      // Add user message (transcription)
      setMessages((prev) => [
        ...prev,
        { role: 'user', text: result.transcription },
      ]);

      // Add assistant message if response exists
      if (result.response) {
        const responseText = result.response;
        setMessages((prev) => [
          ...prev,
          { role: 'assistant', text: responseText, audioUrl },
        ]);
        if (audioUrl) {
          playAudio(audioUrl, messages.length + 1);
        }
      }

      // Show error for partial failures (transcription ok but LLM/TTS failed)
      if (!result.response && result.transcription) {
        const partialMsg = result.error || 'LLM or TTS generation failed';
        setError(partialMsg);
        addToast(partialMsg, 'error');
      }
    } catch (e: any) {
      const msg = e?.detail?.message || e?.message || 'Voice conversation failed';
      setError(msg);
      addToast(msg, 'error');
    } finally {
      setProcessing(false);
    }
  }

  async function handlePointerDown() {
    if (processing || recording) return;
    try {
      await startRecording();
    } catch {
      setRecording(false);
    }
  }

  async function handlePointerUp() {
    if (!recording) return;
    try {
      const blob = await stopRecording();
      if (blob.size < 100) return;
      await handleConversation(blob);
    } catch {
      // error handled — recording state reset in finally
    } finally {
      setRecording(false);
    }
  }

  function clearConversation() {
    messages.forEach((m) => { if (m.audioUrl) URL.revokeObjectURL(m.audioUrl); });
    setMessages([]);
    setError(null);
  }

  const statusText = recording ? 'Listening...' : processing ? 'Thinking...' : 'Tap and hold to talk';
  const statusColor = recording ? 'text-red-500' : processing ? 'text-amber-500' : 'text-gray-400 dark:text-gray-500';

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
        {/* Top bar */}
        <div className="flex items-center justify-between border-b border-gray-200 dark:border-gray-800 px-4 py-2">
          <div className="flex items-center gap-4">
            <h2 className="text-sm font-semibold text-gray-700 dark:text-gray-300">Voice Chat</h2>
            <ServiceStatusLights models={models} services={requiredServices} />
          </div>
          <div className="flex items-center gap-3">
            {!allRunning && (
              <button onClick={() => requiredServices.forEach(s => { if (!models.some(m => m.id === s.id && m.status === 'running')) onStart(s.id); })} className="rounded px-2 py-1 text-[11px] font-medium bg-blue-600/15 text-blue-700 dark:text-blue-400 hover:bg-blue-600/25 transition-colors">Start All</button>
            )}
            <span className={`text-xs font-medium ${statusColor}`}>{statusText}</span>
            <button
              onClick={startNewChat}
              className="rounded border border-gray-200 dark:border-gray-700 px-2 py-1 text-[11px] text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors"
            >
              + New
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
            {messages.length > 0 && (
              <button onClick={() => setShowClearConfirm(true)} className="rounded px-2 py-1 text-[11px] text-gray-500 dark:text-gray-400 hover:text-red-500 dark:hover:text-red-400 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors">Clear</button>
            )}
          </div>
        </div>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto px-4 py-4">
          {messages.length === 0 && (
            <div className="flex h-full items-center justify-center">
              <p className="text-sm text-gray-400 dark:text-gray-600">Hold the button below to start a voice conversation</p>
            </div>
          )}
          <div className="mx-auto max-w-2xl space-y-3">
            {messages.map((msg, i) => (
              <div key={i} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                <div className={`flex items-end gap-2 max-w-[80%] ${msg.role === 'user' ? 'flex-row-reverse' : ''}`}>
                  <div className={`rounded-lg px-4 py-2.5 text-sm leading-relaxed ${
                    msg.role === 'user'
                      ? 'bg-blue-600 dark:bg-blue-700 text-white'
                      : 'bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300'
                  }`}>
                    {msg.text}
                  </div>
                  {msg.audioUrl && (
                    <button
                      onClick={() => playAudio(msg.audioUrl!, i)}
                      className={`shrink-0 flex items-center justify-center w-7 h-7 rounded-full transition-colors ${
                        playingIdx === i
                          ? 'bg-blue-500 text-white'
                          : 'bg-gray-200 dark:bg-gray-700 text-gray-600 dark:text-gray-400 hover:bg-gray-300 dark:hover:bg-gray-600'
                      }`}
                      title={playingIdx === i ? 'Playing...' : 'Play audio'}
                    >
                      <svg className="w-3 h-3" fill="currentColor" viewBox="0 0 16 16"><path d="M4 2.5v11l10-5.5z"/></svg>
                    </button>
                  )}
                </div>
              </div>
            ))}
            {processing && (
              <div className="flex justify-start">
                <div className="flex items-center gap-2 rounded-lg bg-gray-100 dark:bg-gray-800 px-4 py-3">
                  <div className="flex gap-1">
                    <span className="w-2 h-2 bg-gray-400 dark:bg-gray-500 rounded-full animate-bounce [animation-delay:0ms]" />
                    <span className="w-2 h-2 bg-gray-400 dark:bg-gray-500 rounded-full animate-bounce [animation-delay:150ms]" />
                    <span className="w-2 h-2 bg-gray-400 dark:bg-gray-500 rounded-full animate-bounce [animation-delay:300ms]" />
                  </div>
                  <span className="text-xs text-gray-500 dark:text-gray-400">Processing...</span>
                </div>
              </div>
            )}
            <div ref={bottomRef} />
          </div>
        </div>

        {/* Error */}
        {error && (
          <div className="border-t border-gray-200 dark:border-gray-800 bg-red-50 dark:bg-gray-900/50 px-4 py-2">
            <p className="text-xs text-red-600 dark:text-red-400">{error}</p>
          </div>
        )}

        {/* Push-to-talk button */}
        <div className="flex flex-col items-center gap-2 border-t border-gray-200 dark:border-gray-800 py-5">
          <button
            onPointerDown={handlePointerDown}
            onPointerUp={handlePointerUp}
            onPointerLeave={() => { if (recording) { stopRecording().catch(() => {}); setRecording(false); } }}
            disabled={processing}
            className={`flex items-center justify-center rounded-full transition-all select-none touch-none ${
              recording
                ? 'w-20 h-20 bg-red-600 shadow-lg shadow-red-500/40 animate-pulse'
                : processing
                  ? 'w-20 h-20 bg-gray-300 dark:bg-gray-700 cursor-not-allowed'
                  : 'w-20 h-20 bg-blue-600 hover:bg-blue-700 active:bg-red-600 shadow-lg hover:shadow-xl'
            }`}
          >
            <svg className={`w-8 h-8 text-white ${recording ? 'animate-pulse' : ''}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 11a7 7 0 01-14 0m7 7v4m-4 0h8M12 1a3 3 0 00-3 3v7a3 3 0 006 0V4a3 3 0 00-3-3z" />
            </svg>
          </button>
          <span className="text-[11px] text-gray-400 dark:text-gray-500">{statusText}</span>
        </div>
        <ConfirmDialog
          open={showClearConfirm}
          title="Clear Conversation"
          message="This will remove all messages from this conversation. This action cannot be undone."
          confirmLabel="Clear"
          variant="danger"
          onConfirm={() => { clearConversation(); setShowClearConfirm(false); }}
          onCancel={() => setShowClearConfirm(false)}
        />
      </div>
    </div>
  );
}
