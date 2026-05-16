import { useState, useRef, useCallback, useEffect } from 'react';
import { api } from '../api';
import { useToast } from '../components/Toast';
import { AudioTrimmer } from './AudioTrimmer';
import { GenerationHistory } from './GenerationHistory';
import { PronunciationDict } from './PronunciationDict';
import { BatchGeneration } from './BatchGeneration';
import { DialogueEditor } from './DialogueEditor';
import { CompareView } from './CompareView';

type Tab = 'stt' | 'tts' | 'history' | 'dict' | 'batch' | 'dialogue' | 'compare';

interface VoicePreset {
  id: string;
  name: string;
  description: string;
  gender: string;
  accent: string;
  ref_text: string;
  file: string;
  emotions?: string[];
  tags?: string[];
}

export function VoiceStudio({ sttRunning, ttsRunning, applyTemplate, onTemplateApplied }: { sttRunning: boolean; ttsRunning: boolean; applyTemplate?: { category: string; config: Record<string, unknown> } | null; onTemplateApplied?: () => void }) {
  const [tab, setTab] = useState<Tab>('stt');
  const [presets, setPresets] = useState<VoicePreset[]>([]);

  useEffect(() => {
    fetch('/api/v1/voice/presets').then(r => r.json()).then((data: VoicePreset[]) => setPresets(data)).catch(() => {});
  }, []);

  const { addToast } = useToast();

  useEffect(() => {
    if (applyTemplate?.category === 'voice' && applyTemplate.config) {
      const cfg = applyTemplate.config as { tab?: string };
      if (cfg.tab) setTab(cfg.tab as Tab);
      onTemplateApplied?.();
    }
  }, [applyTemplate]);

  async function handleSaveAsTemplate() {
    const name = window.prompt('Template name:');
    if (!name?.trim()) return;
    try {
      await api.createTemplate({ name: name.trim(), category: 'voice', config: JSON.stringify({ tab }) });
      addToast('Template saved', 'success');
    } catch { addToast('Failed to save template', 'error'); }
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between pb-3">
        <div className="flex items-center gap-3">
          <h2 className="text-lg font-semibold">Voice Studio</h2>
          <div className="flex gap-0.5 rounded-lg border border-gray-800 bg-gray-900 p-0.5 overflow-x-auto">
            {([['stt', 'STT'], ['tts', 'TTS'], ['history', 'Hist'], ['dict', 'Dict'], ['batch', 'Batch'], ['dialogue', 'Talk'], ['compare', 'A/B']] as const).map(([id, label]) => (
              <button key={id} onClick={() => setTab(id as Tab)} className={`rounded px-2 py-1 text-[11px] font-medium whitespace-nowrap transition-colors ${tab === id ? 'bg-gray-700 text-white' : 'text-gray-500 hover:text-gray-200'}`}>{label}</button>
            ))}
          </div>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <span className={`rounded px-2 py-0.5 ${sttRunning ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/30' : 'bg-gray-800 text-gray-500 border border-gray-700'}`}>STT {sttRunning ? 'ON' : 'OFF'}</span>
          <span className={`rounded px-2 py-0.5 ${ttsRunning ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/30' : 'bg-gray-800 text-gray-500 border border-gray-700'}`}>TTS {ttsRunning ? 'ON' : 'OFF'}</span>
          <button onClick={handleSaveAsTemplate} className="rounded border border-gray-700 px-2 py-0.5 text-[10px] text-gray-500 hover:text-gray-300 hover:border-gray-600 transition-colors">Save as Template</button>
        </div>
      </div>
      {tab === 'stt' ? <STTTab running={sttRunning} /> : tab === 'tts' ? <TTSTab running={ttsRunning} presets={presets} onPresetsChange={() => fetch('/api/v1/voice/presets').then(r => r.json()).then((data: VoicePreset[]) => setPresets(data))} /> : tab === 'history' ? <GenerationHistory /> : tab === 'dict' ? <PronunciationDict /> : tab === 'batch' ? <BatchGeneration ttsRunning={ttsRunning} presets={presets} /> : tab === 'dialogue' ? <DialogueEditor ttsRunning={ttsRunning} presets={presets} /> : <CompareView ttsRunning={ttsRunning} presets={presets} />}
    </div>
  );
}

// ─── Speech to Text ───────────────────────────────────────────────

function STTTab({ running }: { running: boolean }) {
  const [transcribing, setTranscribing] = useState(false);
  const [result, setResult] = useState<{ text: string; language: string; duration: number } | null>(null);
  const [error, setError] = useState('');
  const [recording, setRecording] = useState(false);
  const [hasRecording, setHasRecording] = useState(false);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);

  const startRecording = useCallback(async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream, { mimeType: 'audio/webm' });
      chunksRef.current = [];
      recorder.ondataavailable = (e) => chunksRef.current.push(e.data);
      recorder.onstop = () => {
        const blob = new Blob(chunksRef.current, { type: 'audio/webm' });
        if (audioUrl) URL.revokeObjectURL(audioUrl);
        setAudioUrl(URL.createObjectURL(blob));
        setHasRecording(true);
        stream.getTracks().forEach((t) => t.stop());
      };
      recorder.start();
      mediaRecorderRef.current = recorder;
      setRecording(true);
      setResult(null);
      setError('');
    } catch {
      setError('Microphone access denied.');
    }
  }, [audioUrl]);

  const stopRecording = useCallback(() => { mediaRecorderRef.current?.stop(); setRecording(false); }, []);

  const handleFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (audioUrl) URL.revokeObjectURL(audioUrl);
    setAudioUrl(URL.createObjectURL(file));
    setHasRecording(true);
    setResult(null);
    setError('');
  };

  const transcribe = async () => {
    if (!hasRecording || !audioUrl) return;
    setTranscribing(true);
    setError('');
    try {
      const resp = await fetch(audioUrl);
      const blob = await resp.blob();
      const file = new File([blob], 'audio.webm', { type: blob.type || 'audio/webm' });
      const data = new FormData();
      data.append('file', file);
      const resp2 = await fetch('/api/v1/voice/transcribe', { method: 'POST', body: data });
      if (!resp2.ok) { const err = await resp2.json().catch(() => ({ detail: 'Transcription failed' })); throw new Error(err.detail || 'Transcription failed'); }
      setResult(await resp2.json());
    } catch (e: any) { setError(e.message || 'Transcription failed'); } finally { setTranscribing(false); }
  };

  useEffect(() => { return () => { if (audioUrl) URL.revokeObjectURL(audioUrl); }; }, []);

  if (!running) return <div className="flex flex-1 items-center justify-center text-gray-500 text-sm">Start Whisper STT from the Models tab to enable transcription.</div>;

  return (
    <div className="flex-1 grid grid-cols-2 gap-4">
      <div className="rounded-lg border border-gray-800 bg-gray-900 p-4 flex flex-col gap-3">
        <h3 className="text-xs font-medium text-gray-400 uppercase tracking-wide">Audio Input</h3>
        <div className="flex items-center gap-3">
          <button onClick={recording ? stopRecording : startRecording} className={`flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium transition-colors ${recording ? 'bg-red-600 text-white' : 'bg-gray-800 border border-gray-700 text-gray-200 hover:border-gray-600'}`}>
            <div className={`h-2 w-2 rounded-full ${recording ? 'bg-white animate-pulse' : 'bg-red-400'}`} />{recording ? 'Stop' : 'Record'}
          </button>
          <span className="text-gray-600 text-xs">or</span>
          <button onClick={() => fileInputRef.current?.click()} className="rounded border border-gray-700 bg-gray-800 px-3 py-1.5 text-xs text-gray-200 hover:border-gray-600">Upload</button>
          <input ref={fileInputRef} type="file" accept="audio/*" className="hidden" onChange={handleFileUpload} />
          {recording && <span className="text-red-400 text-xs animate-pulse">Recording...</span>}
        </div>
        {audioUrl && (
          <div className="flex items-center gap-3">
            <audio src={audioUrl} controls className="flex-1 h-8" />
            <button onClick={transcribe} disabled={transcribing} className="rounded bg-blue-600 px-3 py-1.5 text-xs font-medium hover:bg-blue-500 disabled:opacity-50">{transcribing ? 'Working...' : 'Transcribe'}</button>
          </div>
        )}
      </div>
      <div className="rounded-lg border border-gray-800 bg-gray-900 p-4 flex flex-col">
        <h3 className="text-xs font-medium text-gray-400 uppercase tracking-wide mb-2">Result</h3>
        {error && <div className="text-xs text-red-400 mb-2">{error}</div>}
        {result ? (
          <div className="flex-1 flex flex-col">
            <div className="flex items-center gap-3 text-xs text-gray-500 mb-2"><span>{result.language}</span><span>{result.duration.toFixed(1)}s</span></div>
            <p className="text-sm leading-relaxed flex-1">{result.text}</p>
            <button onClick={() => navigator.clipboard.writeText(result.text)} className="mt-2 rounded px-2 py-1 text-xs bg-gray-800 border border-gray-700 hover:border-gray-600 w-fit">Copy</button>
          </div>
        ) : <div className="flex-1 flex items-center justify-center text-gray-600 text-xs">Transcription will appear here</div>}
      </div>
    </div>
  );
}

// ─── Text to Speech ───────────────────────────────────────────────

function TTSTab({ running, presets, onPresetsChange }: { running: boolean; presets: VoicePreset[]; onPresetsChange: () => void }) {
  const [text, setText] = useState('');
  const [refText, setRefText] = useState('');
  const [speed, setSpeed] = useState(1.0);
  const [cfgStrength, setCfgStrength] = useState(1.0);
  const [nfeStep, setNfeStep] = useState(32);
  const [swayCoef, setSwayCoef] = useState(-1.0);
  const [removeSilence, setRemoveSilence] = useState(false);
  const [seed, setSeed] = useState('');
  const [crossFade, setCrossFade] = useState(0.15);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [refAudioFile, setRefAudioFile] = useState<File | null>(null);
  const [refAudioUrl, setRefAudioUrl] = useState<string | null>(null);
  const [refAudioName, setRefAudioName] = useState('');
  const [synthesizing, setSynthesizing] = useState(false);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [selectedPreset, setSelectedPreset] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState('');
  const [deleteConfirm, setDeleteConfirm] = useState<string | null>(null);
  const [showSaveDialog, setShowSaveDialog] = useState(false);
  const [saveName, setSaveName] = useState('');
  const [trimmingFile, setTrimmingFile] = useState<File | null>(null);
  const [filterText, setFilterText] = useState('');
  const [activeEmotion, setActiveEmotion] = useState('');
  const [ambientTracks, setAmbientTracks] = useState<{id: string; name: string; category: string; duration_seconds: number}[]>([]);
  const [selectedAmbient, setSelectedAmbient] = useState('');
  const [bgVolume, setBgVolume] = useState(0.3);
  const [ducking, setDucking] = useState(true);
  const [mixing, setMixing] = useState(false);
  const [mixedUrl, setMixedUrl] = useState<string | null>(null);
  const [streaming, setStreaming] = useState(false);
  const [streamProgress, setStreamProgress] = useState('');
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [recordingRef, setRecordingRef] = useState(false);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  const refreshPresets = useCallback(() => { onPresetsChange(); }, [onPresetsChange]);

  useEffect(() => {
    fetch('/api/v1/voice/ambient').then(r => r.json()).then(setAmbientTracks).catch(() => {});
  }, []);

  const mixWithAmbient = async () => {
    if (!audioUrl || !selectedAmbient) return;
    setMixing(true);
    try {
      const voiceResp = await fetch(audioUrl);
      const voiceBlob = await voiceResp.blob();
      const fd = new FormData();
      fd.append('voice_audio', voiceBlob, 'voice.wav');
      fd.append('ambient_track_id', selectedAmbient);
      fd.append('bg_volume', String(bgVolume));
      fd.append('ducking', String(ducking));
      const resp = await fetch('/api/v1/voice/mix', { method: 'POST', body: fd });
      if (!resp.ok) throw new Error('Mix failed');
      const blob = await resp.blob();
      if (mixedUrl) URL.revokeObjectURL(mixedUrl);
      setMixedUrl(URL.createObjectURL(blob));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setMixing(false);
    }
  };

  const synthesizeStream = async () => {
    if (!text.trim()) return;
    setStreaming(true);
    setError('');
    if (audioUrl) URL.revokeObjectURL(audioUrl);
    setAudioUrl(null);
    setStreamProgress('Connecting...');

    try {
      const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const wsUrl = `${wsProtocol}//${window.location.host}/api/v1/ws/tts`;
      const ws = new WebSocket(wsUrl);
      ws.binaryType = 'arraybuffer';

      const chunks: ArrayBuffer[] = [];
      let totalBytes = 0;

      ws.onopen = () => {
        setStreamProgress('Generating...');
        ws.send(JSON.stringify({
          text,
          preset_id: selectedPreset || '',
          ref_text: refText,
          speed, cfg_strength: cfgStrength, nfe_step: nfeStep,
          sway_sampling_coef: swayCoef, seed,
          remove_silence: removeSilence, cross_fade_duration: crossFade,
        }));
      };

      ws.onmessage = (event) => {
        if (event.data instanceof ArrayBuffer) {
          chunks.push(event.data);
          totalBytes += event.data.byteLength;
          setStreamProgress(`Streaming: ${(totalBytes / 1024).toFixed(0)} KB`);
        } else {
          // JSON message (done/error)
          try {
            const msg = JSON.parse(event.data);
            if (msg.type === 'done') {
              setStreamProgress('');
              const blob = new Blob(chunks, { type: 'audio/wav' });
              setAudioUrl(URL.createObjectURL(blob));
              setStreaming(false);
              ws.close();
            } else if (msg.type === 'error') {
              setError(msg.message);
              setStreaming(false);
              setStreamProgress('');
              ws.close();
            }
          } catch { /* ignore non-JSON text messages */ }
        }
      };

      ws.onerror = () => {
        setError('WebSocket connection failed');
        setStreaming(false);
        setStreamProgress('');
      };
    } catch (e: any) {
      setError(e.message);
      setStreaming(false);
      setStreamProgress('');
    }
  };

  const selectPreset = async (preset: VoicePreset) => {
    if (selectedPreset === preset.id) return;
    setSelectedPreset(preset.id);
    setRefText(preset.ref_text);
    setRefAudioName(preset.name);
    try {
      const resp = await fetch(`/api/v1/voice/presets/${preset.id}/audio`);
      if (resp.ok) {
        const blob = await resp.blob();
        const file = new File([blob], preset.file, { type: 'audio/wav' });
        setRefAudioFile(file);
        if (refAudioUrl) URL.revokeObjectURL(refAudioUrl);
        setRefAudioUrl(URL.createObjectURL(blob));
      }
    } catch { /* ignore */ }
  };

  const clearRef = () => {
    setSelectedPreset(null);
    setRefAudioFile(null);
    setRefAudioName('');
    setRefText('');
    if (refAudioUrl) URL.revokeObjectURL(refAudioUrl);
    setRefAudioUrl(null);
  };

  const handleRefFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    // Show trimmer for audio files
    setTrimmingFile(file);
  };

  const handleTrimmedAudio = (trimmedFile: File, trimmedUrl: string) => {
    setRefAudioFile(trimmedFile);
    setRefAudioName(trimmedFile.name);
    setSelectedPreset(null);
    if (refAudioUrl) URL.revokeObjectURL(refAudioUrl);
    setRefAudioUrl(trimmedUrl);
    setTrimmingFile(null);
  };

  const startRefRecording = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream, { mimeType: 'audio/webm' });
      chunksRef.current = [];
      recorder.ondataavailable = (e) => chunksRef.current.push(e.data);
      recorder.onstop = () => {
        const blob = new Blob(chunksRef.current, { type: 'audio/webm' });
        const file = new File([blob], 'reference.webm', { type: 'audio/webm' });
        setRefAudioFile(file);
        setRefAudioName('Recorded');
        setSelectedPreset(null);
        if (refAudioUrl) URL.revokeObjectURL(refAudioUrl);
        setRefAudioUrl(URL.createObjectURL(blob));
        stream.getTracks().forEach((t) => t.stop());
      };
      recorder.start();
      mediaRecorderRef.current = recorder;
      setRecordingRef(true);
    } catch { setError('Microphone access denied'); }
  };

  const stopRefRecording = () => { mediaRecorderRef.current?.stop(); setRecordingRef(false); };

  const synthesize = async () => {
    if (!text.trim()) return;
    setSynthesizing(true);
    setError('');
    if (audioUrl) URL.revokeObjectURL(audioUrl);
    setAudioUrl(null);
    try {
      const data = new FormData();
      data.append('text', text);
      data.append('ref_text', refText);
      data.append('speed', String(speed));
      data.append('cfg_strength', String(cfgStrength));
      data.append('nfe_step', String(nfeStep));
      data.append('sway_sampling_coef', String(swayCoef));
      data.append('remove_silence', String(removeSilence));
      data.append('seed', seed);
      data.append('cross_fade_duration', String(crossFade));
      if (refAudioFile) data.append('ref_audio', refAudioFile, refAudioFile.name);
      const resp = await fetch('/api/v1/voice/synthesize', { method: 'POST', body: data });
      if (!resp.ok) { const err = await resp.json().catch(() => ({ detail: 'Synthesis failed' })); throw new Error(err.detail || 'Synthesis failed'); }
      const blob = await resp.blob();
      setAudioUrl(URL.createObjectURL(blob));
    } catch (e: any) { setError(e.message || 'Synthesis failed'); } finally { setSynthesizing(false); }
  };

  // CRUD operations
  const renamePreset = async (id: string) => {
    if (!editName.trim()) { setEditingId(null); return; }
    const form = new FormData();
    form.append('name', editName.trim());
    await fetch(`/api/v1/voice/presets/${id}`, { method: 'PATCH', body: form });
    setEditingId(null);
    refreshPresets();
  };

  const deletePreset = async (id: string) => {
    await fetch(`/api/v1/voice/presets/${id}`, { method: 'DELETE' });
    if (selectedPreset === id) clearRef();
    setDeleteConfirm(null);
    refreshPresets();
  };

  const saveAsPreset = async () => {
    if (!saveName.trim() || !refAudioFile) return;
    const form = new FormData();
    form.append('name', saveName.trim());
    form.append('description', '');
    form.append('gender', 'unknown');
    form.append('accent', '');
    form.append('ref_text', refText);
    form.append('audio', refAudioFile, refAudioFile.name);
    await fetch('/api/v1/voice/presets', { method: 'POST', body: form });
    setShowSaveDialog(false);
    setSaveName('');
    refreshPresets();
  };

  useEffect(() => { return () => { if (audioUrl) URL.revokeObjectURL(audioUrl); if (refAudioUrl) URL.revokeObjectURL(refAudioUrl); }; }, []);

  if (!running) return <div className="flex flex-1 items-center justify-center text-gray-500 text-sm">Start F5-TTS from the Models tab to enable speech synthesis.</div>;

  return (
    <div className="flex-1 flex flex-col gap-3 overflow-hidden">
      {/* Row 1: Voice presets with CRUD */}
      {presets.length > 0 && (() => {
        const filtered = presets.filter(p => {
          if (filterText && !p.name.toLowerCase().includes(filterText.toLowerCase()) && !p.description.toLowerCase().includes(filterText.toLowerCase())) return false;
          if (activeEmotion && !(p.emotions || []).some(e => e.toLowerCase() === activeEmotion.toLowerCase())) return false;
          return true;
        });
        // Collect unique emotions
        const allEmotions = [...new Set(presets.flatMap(p => p.emotions || []))].sort();
        return (<>
          <div className="flex items-center gap-1.5 flex-wrap">
            <input type="text" value={filterText} onChange={e => setFilterText(e.target.value)} placeholder="Filter..." className="rounded border border-gray-700 bg-gray-800 px-1.5 py-0.5 text-[10px] text-gray-300 placeholder-gray-600 focus:border-indigo-500 focus:outline-none w-20" />
            {activeEmotion ? (
              <button onClick={() => setActiveEmotion('')} className="rounded border border-indigo-500/50 bg-indigo-500/10 px-1.5 py-0.5 text-[10px] text-indigo-400">{activeEmotion} ✕</button>
            ) : (
              allEmotions.slice(0, 6).map(e => (
                <button key={e} onClick={() => setActiveEmotion(e)} className="rounded border border-gray-700 bg-gray-800 px-1.5 py-0.5 text-[10px] text-gray-500 hover:text-gray-300 hover:border-gray-600 capitalize">{e}</button>
              ))
            )}
          </div>
        <div className="flex flex-wrap gap-1.5 items-center">
          {filtered.map((preset) => (
            <div key={preset.id} className="group relative">
              {editingId === preset.id ? (
                <form onSubmit={(e) => { e.preventDefault(); renamePreset(preset.id); }} className="flex items-center gap-1">
                  <input
                    type="text" value={editName} onChange={(e) => setEditName(e.target.value)} autoFocus
                    onKeyDown={(e) => { if (e.key === 'Escape') setEditingId(null); }}
                    className="rounded border border-blue-500 bg-gray-800 px-2 py-1 text-xs text-white w-28 focus:outline-none"
                  />
                  <button type="submit" className="text-xs text-blue-400 hover:text-blue-300">OK</button>
                  <button type="button" onClick={() => setEditingId(null)} className="text-xs text-gray-500 hover:text-gray-300">X</button>
                </form>
              ) : deleteConfirm === preset.id ? (
                <div className="flex items-center gap-1">
                  <span className="text-[10px] text-red-400">Delete?</span>
                  <button onClick={() => deletePreset(preset.id)} className="text-[10px] text-red-400 hover:text-red-300 font-medium">Yes</button>
                  <button onClick={() => setDeleteConfirm(null)} className="text-[10px] text-gray-500 hover:text-gray-300">No</button>
                </div>
              ) : (
                <button
                  onClick={() => selectPreset(preset)}
                  className={`rounded border px-2.5 py-1 text-xs transition-colors ${
                    selectedPreset === preset.id
                      ? 'border-blue-500 bg-blue-500/10 text-blue-300'
                      : 'border-gray-700 bg-gray-800 text-gray-400 hover:border-gray-600 hover:text-gray-200'
                  }`}
                >
                  {preset.name}
                </button>
              )}
              {/* Hover actions — show on group-hover unless editing/confirming */}
              {editingId !== preset.id && deleteConfirm !== preset.id && (
                <div className="absolute -top-1 -right-1 hidden group-hover:flex gap-0.5 z-10">
                  <button
                    onClick={(e) => { e.stopPropagation(); setEditingId(preset.id); setEditName(preset.name); }}
                    className="rounded bg-gray-700 px-1 py-0.5 text-[9px] text-gray-400 hover:text-white hover:bg-gray-600"
                    title="Rename"
                  >✎</button>
                  <button
                    onClick={(e) => { e.stopPropagation(); setDeleteConfirm(preset.id); }}
                    className="rounded bg-gray-700 px-1 py-0.5 text-[9px] text-gray-400 hover:text-red-400 hover:bg-gray-600"
                    title="Delete"
                  >✕</button>
                </div>
              )}
            </div>
          ))}
          {/* Save current recording as preset */}
          {refAudioFile && !selectedPreset && (
            <button onClick={() => setShowSaveDialog(true)} className="rounded border border-dashed border-gray-600 px-2.5 py-1 text-xs text-gray-500 hover:text-gray-300 hover:border-gray-500">+ Save as Preset</button>
          )}
        </div>
        </>);
      })()}

      {/* Save dialog */}
      {showSaveDialog && (
        <div className="rounded border border-blue-500/30 bg-blue-500/5 p-2 flex items-center gap-2">
          <span className="text-xs text-gray-400">Name:</span>
          <input type="text" value={saveName} onChange={(e) => setSaveName(e.target.value)} autoFocus placeholder="Voice name..." onKeyDown={(e) => { if (e.key === 'Enter') saveAsPreset(); if (e.key === 'Escape') setShowSaveDialog(false); }} className="rounded border border-gray-700 bg-gray-800 px-2 py-1 text-xs text-white w-40 focus:border-blue-500 focus:outline-none" />
          <button onClick={saveAsPreset} disabled={!saveName.trim()} className="rounded bg-blue-600 px-2 py-1 text-xs font-medium hover:bg-blue-500 disabled:opacity-50">Save</button>
          <button onClick={() => setShowSaveDialog(false)} className="text-xs text-gray-500 hover:text-gray-300">Cancel</button>
        </div>
      )}

      {/* Audio trimmer */}
      {trimmingFile && (
        <AudioTrimmer
          file={trimmingFile}
          onUse={handleTrimmedAudio}
          onCancel={() => setTrimmingFile(null)}
        />
      )}

      {/* Row 2: Main controls */}
      <div className="grid grid-cols-[260px_1fr_220px] gap-2 flex-1 min-h-0">
        {/* Col 1: Voice reference */}
        <div className={`rounded-lg border ${selectedPreset ? 'border-purple-500/20 bg-purple-500/5' : 'border-gray-800 bg-gray-900'} p-2.5 flex flex-col gap-1.5 overflow-y-auto`}>
          <div className="flex items-center justify-between">
            <h3 className="text-[10px] font-medium text-purple-400 uppercase tracking-wide">Voice</h3>
            {refAudioName && <button onClick={clearRef} className="text-[10px] text-gray-500 hover:text-gray-300">Clear</button>}
          </div>
          <div className="flex items-center gap-2">
            <button onClick={recordingRef ? stopRefRecording : startRefRecording} className={`flex items-center gap-1 rounded px-2 py-1 text-xs transition-colors ${recordingRef ? 'bg-red-600 text-white' : 'bg-gray-800 border border-gray-700 text-gray-300 hover:border-gray-600'}`}>
              <div className={`h-1.5 w-1.5 rounded-full ${recordingRef ? 'bg-white animate-pulse' : 'bg-purple-400'}`} />{recordingRef ? 'Stop' : 'Rec'}
            </button>
            <button onClick={() => fileInputRef.current?.click()} className="rounded border border-gray-700 bg-gray-800 px-2 py-1 text-xs text-gray-300 hover:border-gray-600">Upload</button>
            <input ref={fileInputRef} type="file" accept="audio/*" className="hidden" onChange={handleRefFileUpload} />
          </div>
          {refAudioUrl && (
            <div>
              <div className="text-[10px] text-gray-500 mb-0.5">{refAudioName}</div>
              <audio src={refAudioUrl} controls className="w-full h-7" />
            </div>
          )}
          <div>
            <input type="text" value={refText} onChange={(e) => setRefText(e.target.value)} placeholder="Reference text..." className="w-full rounded border border-gray-700 bg-gray-800 px-2 py-1.5 text-xs placeholder-gray-600 focus:border-purple-500 focus:outline-none" />
          </div>
        </div>

        {/* Col 2: Text input + output */}
        <div className="flex flex-col gap-3">
          <div className="rounded-lg border border-gray-800 bg-gray-900 p-3 flex flex-col gap-2 flex-1">
            <textarea value={text} onChange={(e) => setText(e.target.value)} placeholder="Enter text to synthesize... Use [slow]...[/slow] [fast]...[/fast] [whisper]...[/whisper] [break] [pause:1s]" rows={3} className="w-full rounded border border-gray-700 bg-gray-800 px-2 py-1.5 text-sm placeholder-gray-600 focus:border-blue-500 focus:outline-none resize-none flex-1" />
            <div className="flex items-center gap-1">
              {(['slow', 'fast', 'whisper'] as const).map(tag => (
                <button key={tag} onClick={() => setText(t => `${t}[${tag}] [/${tag}]`)} className="rounded border border-gray-700 bg-gray-800 px-1.5 py-0.5 text-[9px] text-gray-500 hover:text-gray-300 hover:border-gray-600">{tag}</button>
              ))}
              <button onClick={() => setText(t => `${t}[break] `)} className="rounded border border-gray-700 bg-gray-800 px-1.5 py-0.5 text-[9px] text-gray-500 hover:text-gray-300 hover:border-gray-600">break</button>
              <button onClick={() => setText(t => `${t}[pause:1s] `)} className="rounded border border-gray-700 bg-gray-800 px-1.5 py-0.5 text-[9px] text-gray-500 hover:text-gray-300 hover:border-gray-600">pause</button>
            </div>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <label className="text-[10px] text-gray-500">Speed</label>
                <input type="range" min="0.5" max="2.0" step="0.1" value={speed} onChange={(e) => setSpeed(parseFloat(e.target.value))} className="w-16 accent-blue-500" />
                <span className="text-[10px] text-gray-500 w-6">{speed}x</span>
              </div>
              <button onClick={synthesize} disabled={synthesizing || !text.trim()} className="rounded bg-blue-600 px-4 py-1.5 text-xs font-medium hover:bg-blue-500 disabled:opacity-50">{synthesizing ? 'Synthesizing...' : 'Generate'}</button>
              <button onClick={synthesizeStream} disabled={streaming || !text.trim()} className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-medium hover:bg-cyan-500 disabled:opacity-50">{streaming ? streamProgress || 'Streaming...' : 'Stream'}</button>
            </div>
          </div>
          {error && <div className="rounded border border-red-500/30 bg-red-500/5 p-2 text-xs text-red-400">{error}</div>}
          {audioUrl && (
            <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3 flex items-center gap-3">
              <audio src={audioUrl} controls className="flex-1 h-8" />
              <a href={audioUrl} download="speech.wav" className="rounded px-2 py-1 text-xs bg-gray-800 border border-gray-700 hover:border-gray-600">Save</a>
            </div>
          )}
          {/* Ambient mixer */}
          {audioUrl && ambientTracks.length > 0 && (
            <div className="rounded-lg border border-yellow-500/20 bg-yellow-500/5 p-2.5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[10px] text-yellow-400/70 uppercase tracking-wide font-medium">Ambient Mix</span>
              </div>
              <div className="flex items-center gap-2">
                <select value={selectedAmbient} onChange={e => setSelectedAmbient(e.target.value)} className="flex-1 rounded border border-gray-700 bg-gray-800 px-2 py-1 text-xs text-gray-300 focus:outline-none">
                  <option value="">No background</option>
                  {ambientTracks.map(t => <option key={t.id} value={t.id}>{t.name} ({t.duration_seconds}s)</option>)}
                </select>
                <div className="flex items-center gap-1">
                  <input type="range" min="0" max="1" step="0.05" value={bgVolume} onChange={e => setBgVolume(parseFloat(e.target.value))} className="w-12 accent-yellow-500" />
                  <span className="text-[9px] text-gray-500 w-6">{bgVolume.toFixed(1)}</span>
                </div>
                <label className="flex items-center gap-1 text-[10px] text-gray-500 cursor-pointer">
                  <input type="checkbox" checked={ducking} onChange={e => setDucking(e.target.checked)} className="accent-yellow-500" />
                  Duck
                </label>
                <button onClick={mixWithAmbient} disabled={!selectedAmbient || mixing} className="rounded bg-yellow-600 px-2 py-1 text-[10px] font-medium text-white hover:bg-yellow-500 disabled:opacity-50">
                  {mixing ? 'Mixing...' : 'Mix'}
                </button>
              </div>
              {mixedUrl && (
                <div className="flex items-center gap-2">
                  <audio src={mixedUrl} controls className="flex-1 h-7" />
                  <a href={mixedUrl} download="mixed.wav" className="text-[10px] text-yellow-400 hover:text-yellow-300">Save</a>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Col 3: Advanced controls */}
        <div className="rounded-lg border border-gray-800 bg-gray-900 p-3 flex flex-col gap-2 overflow-y-auto">
          <button onClick={() => setShowAdvanced(!showAdvanced)} className="flex items-center justify-between text-xs font-medium text-gray-400 uppercase tracking-wide">
            <span>Advanced</span>
            <span className="text-gray-600">{showAdvanced ? '▲' : '▼'}</span>
          </button>
          {showAdvanced && (
            <div className="space-y-2.5">
              <div>
                <div className="flex items-center justify-between mb-0.5">
                  <label className="text-[10px] text-gray-500">CFG Strength</label>
                  <span className="text-[10px] text-gray-600">{cfgStrength}</span>
                </div>
                <input type="range" min="0.5" max="5.0" step="0.1" value={cfgStrength} onChange={(e) => setCfgStrength(parseFloat(e.target.value))} className="w-full accent-blue-500 h-1" />
                <div className="flex justify-between text-[9px] text-gray-600"><span>Generic</span><span>Clone</span></div>
              </div>
              <div>
                <div className="flex items-center justify-between mb-0.5">
                  <label className="text-[10px] text-gray-500">Quality Steps</label>
                  <span className="text-[10px] text-gray-600">{nfeStep}</span>
                </div>
                <input type="range" min="8" max="64" step="4" value={nfeStep} onChange={(e) => setNfeStep(parseInt(e.target.value))} className="w-full accent-blue-500 h-1" />
                <div className="flex justify-between text-[9px] text-gray-600"><span>Fast</span><span>Quality</span></div>
              </div>
              <div>
                <div className="flex items-center justify-between mb-0.5">
                  <label className="text-[10px] text-gray-500">Variation</label>
                  <span className="text-[10px] text-gray-600">{swayCoef}</span>
                </div>
                <input type="range" min="-1.0" max="1.0" step="0.1" value={swayCoef} onChange={(e) => setSwayCoef(parseFloat(e.target.value))} className="w-full accent-blue-500 h-1" />
                <div className="flex justify-between text-[9px] text-gray-600"><span>Consistent</span><span>Random</span></div>
              </div>
              <div>
                <label className="text-[10px] text-gray-500 block mb-0.5">Seed</label>
                <input type="text" value={seed} onChange={(e) => setSeed(e.target.value)} placeholder="Random" className="w-full rounded border border-gray-700 bg-gray-800 px-2 py-1 text-xs placeholder-gray-600 focus:border-blue-500 focus:outline-none" />
              </div>
              <label className="flex items-center gap-2 text-xs text-gray-400 cursor-pointer">
                <input type="checkbox" checked={removeSilence} onChange={(e) => setRemoveSilence(e.target.checked)} className="accent-blue-500" />
                Remove silence
              </label>
              <div>
                <div className="flex items-center justify-between mb-0.5">
                  <label className="text-[10px] text-gray-500">Crossfade</label>
                  <span className="text-[10px] text-gray-600">{crossFade}s</span>
                </div>
                <input type="range" min="0" max="1.0" step="0.05" value={crossFade} onChange={(e) => setCrossFade(parseFloat(e.target.value))} className="w-full accent-blue-500 h-1" />
                <div className="flex justify-between text-[9px] text-gray-600"><span>None</span><span>Smooth</span></div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
