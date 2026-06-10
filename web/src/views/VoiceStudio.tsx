import { useState, useRef, useCallback, useEffect } from 'react';
import { api } from '../api';
import { useToast } from '../components/Toast';
import { AudioTrimmer } from './AudioTrimmer';
import { GenerationHistory } from './GenerationHistory';
import { PronunciationDict } from './PronunciationDict';
import { BatchGeneration } from './BatchGeneration';
import { DialogueEditor } from './DialogueEditor';
import { CompareView } from './CompareView';
import { ConfirmDialog } from '../components/ConfirmDialog';

type Tab = 'synthesize' | 'presets' | 'history' | 'tools';
type ToolTab = 'stt' | 'batch' | 'dialogue' | 'compare' | 'dict' | 'markup';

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
  const [tab, setTab] = useState<Tab>('synthesize');
  const [toolTab, setToolTab] = useState<ToolTab>('stt');
  const [presets, setPresets] = useState<VoicePreset[]>([]);

  useEffect(() => {
    api.listVoicePresets().then((data) => setPresets(data as VoicePreset[])).catch(() => {});
  }, []);

  const { addToast } = useToast();

  useEffect(() => {
    if (applyTemplate?.category === 'voice' && applyTemplate.config) {
      const cfg = applyTemplate.config as { tab?: string };
      if (cfg.tab) {
        const toolTabs = ['stt', 'batch', 'dialogue', 'compare', 'dict', 'markup'];
        if (toolTabs.includes(cfg.tab)) {
          setTab('tools');
          setToolTab(cfg.tab as ToolTab);
        } else {
          setTab(cfg.tab as Tab);
        }
      }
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

  const refreshPresets = useCallback(() => {
    api.listVoicePresets().then((data) => setPresets(data as VoicePreset[])).catch(() => {});
  }, []);

  const mainTabs: { id: Tab; label: string }[] = [
    { id: 'synthesize', label: 'Synthesize' },
    { id: 'presets', label: 'Presets' },
    { id: 'history', label: 'History' },
    { id: 'tools', label: 'Tools' },
  ];

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-gray-800 pb-4 mb-4">
        <div className="flex items-center gap-4">
          <h2 className="text-lg font-semibold text-white">Voice Studio</h2>
          <div className="flex rounded-lg bg-gray-900 p-1 border border-gray-800">
            {mainTabs.map(({ id, label }) => (
              <button
                key={id}
                onClick={() => setTab(id)}
                className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                  tab === id
                    ? 'bg-gray-700 text-white shadow-sm'
                    : 'text-gray-500 hover:text-gray-300'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
        <div className="flex items-center gap-3">
          <span className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium ${sttRunning ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20' : 'bg-gray-900 text-gray-500 border border-gray-800'}`}>
            <span className={`h-1.5 w-1.5 rounded-full ${sttRunning ? 'bg-emerald-400' : 'bg-gray-600'}`} />
            STT
          </span>
          <span className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium ${ttsRunning ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20' : 'bg-gray-900 text-gray-500 border border-gray-800'}`}>
            <span className={`h-1.5 w-1.5 rounded-full ${ttsRunning ? 'bg-emerald-400' : 'bg-gray-600'}`} />
            TTS
          </span>
          <button onClick={handleSaveAsTemplate} className="rounded-md border border-gray-700 px-2.5 py-1 text-xs text-gray-500 hover:text-gray-300 hover:border-gray-600 transition-colors">
            Save Template
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto min-h-0">
        {tab === 'synthesize' ? (
          <SynthesizeTab running={ttsRunning} presets={presets} onPresetsChange={refreshPresets} />
        ) : tab === 'presets' ? (
          <PresetsTab presets={presets} onPresetsChange={refreshPresets} ttsRunning={ttsRunning} />
        ) : tab === 'history' ? (
          <div className="p-2"><GenerationHistory /></div>
        ) : (
          <ToolsTab activeTool={toolTab} onToolChange={setToolTab} sttRunning={sttRunning} ttsRunning={ttsRunning} presets={presets} />
        )}
      </div>
    </div>
  );
}

function ToolsTab({ activeTool, onToolChange, sttRunning, ttsRunning, presets }: {
  activeTool: ToolTab;
  onToolChange: (t: ToolTab) => void;
  sttRunning: boolean;
  ttsRunning: boolean;
  presets: VoicePreset[];
}) {
  const tools: { id: ToolTab; label: string; desc: string }[] = [
    { id: 'stt', label: 'Speech to Text', desc: 'Transcribe audio recordings' },
    { id: 'batch', label: 'Batch Generation', desc: 'Process multiple texts at once' },
    { id: 'dialogue', label: 'Dialogue Editor', desc: 'Multi-speaker conversations' },
    { id: 'compare', label: 'A/B Compare', desc: 'Compare different voices' },
    { id: 'dict', label: 'Pronunciation', desc: 'Custom pronunciation dictionary' },
    { id: 'markup', label: 'Markup Synthesis', desc: 'SSML-like control tags for emphasis and pacing' },
  ];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex gap-2 flex-wrap">
        {tools.map(({ id, label, desc }) => (
          <button
            key={id}
            onClick={() => onToolChange(id)}
            className={`rounded-lg border px-4 py-2.5 text-left transition-colors ${
              activeTool === id
                ? 'border-blue-500/40 bg-blue-500/10'
                : 'border-gray-800 bg-gray-900 hover:border-gray-700'
            }`}
          >
            <div className={`text-xs font-medium ${activeTool === id ? 'text-blue-300' : 'text-gray-300'}`}>{label}</div>
            <div className="text-[10px] text-gray-500 mt-0.5">{desc}</div>
          </button>
        ))}
      </div>

      <div className="rounded-lg border border-gray-800 bg-gray-950 p-4">
        {activeTool === 'stt' ? <STTTab running={sttRunning} /> :
         activeTool === 'batch' ? <BatchGeneration ttsRunning={ttsRunning} presets={presets} /> :
         activeTool === 'dialogue' ? <DialogueEditor ttsRunning={ttsRunning} presets={presets} /> :
         activeTool === 'compare' ? <CompareView ttsRunning={ttsRunning} presets={presets} /> :
         activeTool === 'markup' ? <MarkupTab running={ttsRunning} presets={presets} /> :
         <PronunciationDict />}
      </div>
    </div>
  );
}

function PresetsTab({ presets, onPresetsChange, ttsRunning: _ttsRunning }: { presets: VoicePreset[]; onPresetsChange: () => void; ttsRunning: boolean }) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState('');
  const [deleteConfirm, setDeleteConfirm] = useState<string | null>(null);
  const [saveName, setSaveName] = useState('');
  const [showSaveDialog, setShowSaveDialog] = useState(false);
  const [filterText, setFilterText] = useState('');
  const [activeEmotion, setActiveEmotion] = useState('');
  const [refAudioFile, setRefAudioFile] = useState<File | null>(null);
  const [refAudioUrl, setRefAudioUrl] = useState<string | null>(null);
  const [refAudioName, setRefAudioName] = useState('');
  const [refText, setRefText] = useState('');
  const [trimmingFile, setTrimmingFile] = useState<File | null>(null);
  const [recordingRef, setRecordingRef] = useState(false);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const allEmotions = [...new Set(presets.flatMap(p => p.emotions || []))].sort();

  const audioUrlsRef = useRef<string[]>([]);
  const createTrackedUrl = (blob: Blob): string => {
    const url = URL.createObjectURL(blob);
    audioUrlsRef.current.push(url);
    return url;
  };

  const filtered = presets.filter(p => {
    if (filterText && !p.name.toLowerCase().includes(filterText.toLowerCase()) && !p.description.toLowerCase().includes(filterText.toLowerCase())) return false;
    if (activeEmotion && !(p.emotions || []).some(e => e.toLowerCase() === activeEmotion.toLowerCase())) return false;
    return true;
  });

  const renamePreset = async (id: string) => {
    if (!editName.trim()) { setEditingId(null); return; }
    const form = new FormData();
    form.append('name', editName.trim());
    await api.updateVoicePreset(id, form);
    setEditingId(null);
    onPresetsChange();
  };

  const deletePreset = async (id: string) => {
    await api.deleteVoicePreset(id);
    setDeleteConfirm(null);
    onPresetsChange();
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
    await api.createVoicePreset(form);
    setShowSaveDialog(false);
    setSaveName('');
    onPresetsChange();
  };

  const handleRefFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setTrimmingFile(file);
  };

  const handleTrimmedAudio = (trimmedFile: File, trimmedUrl: string) => {
    setRefAudioFile(trimmedFile);
    setRefAudioName(trimmedFile.name);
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
        if (refAudioUrl) URL.revokeObjectURL(refAudioUrl);
        setRefAudioUrl(createTrackedUrl(blob));
        stream.getTracks().forEach((t) => t.stop());
      };
      recorder.start();
      mediaRecorderRef.current = recorder;
      setRecordingRef(true);
    } catch { /* ignore */ }
  };

  const stopRefRecording = () => { mediaRecorderRef.current?.stop(); setRecordingRef(false); };

  useEffect(() => {
    return () => {
      audioUrlsRef.current.forEach(url => URL.revokeObjectURL(url));
    };
  }, []);

  return (
    <div className="space-y-4">
      <div className="rounded-lg border border-gray-800 bg-gray-950 p-4">
        <h3 className="text-sm font-medium text-white mb-3">Create Preset</h3>
        <div className="flex flex-wrap items-center gap-2 mb-3">
          <button onClick={recordingRef ? stopRefRecording : startRefRecording} className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${recordingRef ? 'bg-red-600 text-white' : 'bg-gray-800 border border-gray-700 text-gray-300 hover:border-gray-600'}`}>
            <span className={`h-2 w-2 rounded-full ${recordingRef ? 'bg-white animate-pulse' : 'bg-red-400'}`} />
            {recordingRef ? 'Stop' : 'Record'}
          </button>
          <span className="text-gray-600 text-xs">or</span>
          <button onClick={() => fileInputRef.current?.click()} className="rounded-md border border-gray-700 bg-gray-800 px-3 py-1.5 text-xs text-gray-300 hover:border-gray-600">Upload Audio</button>
          <input ref={fileInputRef} type="file" accept="audio/*" className="hidden" onChange={handleRefFileUpload} />
        </div>
        {trimmingFile && (
          <AudioTrimmer file={trimmingFile} onUse={handleTrimmedAudio} onCancel={() => setTrimmingFile(null)} />
        )}
        {refAudioUrl && (
          <div className="flex items-center gap-3 mb-3">
            <span className="text-xs text-gray-400">{refAudioName}</span>
            <audio src={refAudioUrl} controls className="h-7 flex-shrink-0" />
          </div>
        )}
        {refAudioUrl && (
          <div className="flex items-center gap-2">
            <input type="text" value={refText} onChange={(e) => setRefText(e.target.value)} placeholder="Reference text..." className="rounded-md border border-gray-700 bg-gray-800 px-3 py-1.5 text-xs text-gray-300 placeholder-gray-600 focus:border-blue-500 focus:outline-none w-64" />
            <button onClick={() => setShowSaveDialog(true)} className="rounded-md bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-500">Save as Preset</button>
          </div>
        )}
        {showSaveDialog && (
          <div className="mt-2 rounded-md border border-blue-500/30 bg-blue-500/5 p-3 flex items-center gap-2">
            <input type="text" value={saveName} onChange={(e) => setSaveName(e.target.value)} autoFocus placeholder="Preset name..." onKeyDown={(e) => { if (e.key === 'Enter') saveAsPreset(); if (e.key === 'Escape') setShowSaveDialog(false); }} className="rounded-md border border-gray-700 bg-gray-800 px-3 py-1.5 text-xs text-white w-48 focus:border-blue-500 focus:outline-none" />
            <button onClick={saveAsPreset} disabled={!saveName.trim()} className="rounded-md bg-blue-600 px-3 py-1.5 text-xs font-medium hover:bg-blue-500 disabled:opacity-50">Save</button>
            <button onClick={() => setShowSaveDialog(false)} className="text-xs text-gray-500 hover:text-gray-300">Cancel</button>
          </div>
        )}
      </div>

      <div className="rounded-lg border border-gray-800 bg-gray-950 p-4">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-medium text-white">Voice Presets ({presets.length})</h3>
        </div>
        <div className="flex items-center gap-2 mb-3 flex-wrap">
          <input type="text" value={filterText} onChange={e => setFilterText(e.target.value)} placeholder="Search presets..." className="rounded-md border border-gray-700 bg-gray-800 px-3 py-1.5 text-xs text-gray-300 placeholder-gray-600 focus:border-blue-500 focus:outline-none w-40" />
          {activeEmotion ? (
            <button onClick={() => setActiveEmotion('')} className="rounded-md border border-indigo-500/40 bg-indigo-500/10 px-2.5 py-1 text-xs text-indigo-400">{activeEmotion} x</button>
          ) : (
            allEmotions.slice(0, 8).map(e => (
              <button key={e} onClick={() => setActiveEmotion(e)} className="rounded-md border border-gray-700 bg-gray-800 px-2.5 py-1 text-xs text-gray-500 hover:text-gray-300 hover:border-gray-600 capitalize">{e}</button>
            ))
          )}
        </div>
        {filtered.length === 0 ? (
          <div className="py-8 text-center text-sm text-gray-600">No presets found</div>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-2">
            {filtered.map((preset) => (
              <div key={preset.id} className="group relative rounded-lg border border-gray-800 bg-gray-900 p-3 hover:border-gray-700 transition-colors">
                {editingId === preset.id ? (
                  <form onSubmit={(e) => { e.preventDefault(); renamePreset(preset.id); }} className="flex items-center gap-1">
                    <input type="text" value={editName} onChange={(e) => setEditName(e.target.value)} autoFocus onKeyDown={(e) => { if (e.key === 'Escape') setEditingId(null); }} className="rounded border border-blue-500 bg-gray-800 px-2 py-1 text-xs text-white w-full focus:outline-none" />
                    <button type="submit" className="text-xs text-blue-400 hover:text-blue-300">OK</button>
                    <button type="button" onClick={() => setEditingId(null)} className="text-xs text-gray-500 hover:text-gray-300">X</button>
                  </form>
                ) : deleteConfirm === preset.id ? (
                  <div className="flex items-center gap-2">
                    <span className="text-xs text-red-400">Delete {preset.name}?</span>
                    <button onClick={() => deletePreset(preset.id)} className="text-xs text-red-400 hover:text-red-300 font-medium">Yes</button>
                    <button onClick={() => setDeleteConfirm(null)} className="text-xs text-gray-500 hover:text-gray-300">No</button>
                  </div>
                ) : (
                  <>
                    <div className="text-xs font-medium text-gray-200">{preset.name}</div>
                    {preset.description && <div className="text-[10px] text-gray-500 mt-0.5 line-clamp-1">{preset.description}</div>}
                    {preset.emotions && preset.emotions.length > 0 && (
                      <div className="flex gap-1 mt-1.5 flex-wrap">
                        {preset.emotions.map(e => (
                          <span key={e} className="rounded bg-gray-800 px-1.5 py-0.5 text-[9px] text-gray-500 capitalize">{e}</span>
                        ))}
                      </div>
                    )}
                    <div className="absolute top-1.5 right-1.5 hidden group-hover:flex gap-0.5">
                      <button onClick={() => { setEditingId(preset.id); setEditName(preset.name); }} className="rounded bg-gray-700 px-1 py-0.5 text-[9px] text-gray-400 hover:text-white hover:bg-gray-600">Edit</button>
                      <button onClick={() => setDeleteConfirm(preset.id)} className="rounded bg-gray-700 px-1 py-0.5 text-[9px] text-gray-400 hover:text-red-400 hover:bg-gray-600">Del</button>
                    </div>
                  </>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
      <ConfirmDialog
        open={deleteConfirm !== null}
        title="Delete Voice Preset"
        message="This voice preset will be permanently deleted. This action cannot be undone."
        confirmLabel="Delete"
        variant="danger"
        onConfirm={() => deleteConfirm && deletePreset(deleteConfirm)}
        onCancel={() => setDeleteConfirm(null)}
      />
    </div>
  );
}

function SynthesizeTab({ running, presets, onPresetsChange: _onPresetsChange }: { running: boolean; presets: VoicePreset[]; onPresetsChange: () => void }) {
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
  const [showRefAudio, setShowRefAudio] = useState(false);
  const [refAudioFile, setRefAudioFile] = useState<File | null>(null);
  const [refAudioUrl, setRefAudioUrl] = useState<string | null>(null);
  const [refAudioName, setRefAudioName] = useState('');
  const [synthesizing, setSynthesizing] = useState(false);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [selectedPreset, setSelectedPreset] = useState<string | null>(null);
  const [trimmingFile, setTrimmingFile] = useState<File | null>(null);
  const [ambientTracks, setAmbientTracks] = useState<{id: string; name: string; category: string; duration_seconds: number}[]>([]);
  const [selectedAmbient, setSelectedAmbient] = useState('');
  const [bgVolume, setBgVolume] = useState(0.3);
  const [ducking, setDucking] = useState(true);
  const [mixing, setMixing] = useState(false);
  const [mixedUrl, setMixedUrl] = useState<string | null>(null);
  const [streaming, setStreaming] = useState(false);
  const [streamProgress, setStreamProgress] = useState('');
  const [recordingRef, setRecordingRef] = useState(false);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const audioUrlsRef = useRef<string[]>([]);
  const createTrackedUrl = (blob: Blob): string => {
    const url = URL.createObjectURL(blob);
    audioUrlsRef.current.push(url);
    return url;
  };

  useEffect(() => {
    api.listAmbientTracks().then(setAmbientTracks).catch(() => {});
  }, []);

  const mixWithAmbient = async () => {
    if (!audioUrl || !selectedAmbient) return;
    setMixing(true);
    try {
      const voiceResp = await fetch(audioUrl);
      const voiceBlob = await voiceResp.blob();
      const { blob } = await api.mixVoiceWithAmbient(voiceBlob, selectedAmbient, bgVolume, ducking);
      if (mixedUrl) URL.revokeObjectURL(mixedUrl);
      setMixedUrl(createTrackedUrl(blob));
    } catch (e: any) {
      setError(e?.detail || e.message || 'Mix failed');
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
          try {
            const msg = JSON.parse(event.data);
            if (msg.type === 'done') {
              setStreamProgress('');
              const blob = new Blob(chunks, { type: 'audio/wav' });
              setAudioUrl(createTrackedUrl(blob));
              setStreaming(false);
              ws.close();
            } else if (msg.type === 'error') {
              setError(msg.message);
              setStreaming(false);
              setStreamProgress('');
              ws.close();
            }
          } catch { /* ignore */ }
        }
      };

      ws.onerror = () => {
        setError('WebSocket connection failed');
        setStreaming(false);
        setStreamProgress('');
        ws.close();
      };
    } catch (e: any) {
      setError(e.message);
      setStreaming(false);
      setStreamProgress('');
    }
  };

  const synthesizeHTTPStream = async () => {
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
      if (selectedPreset) data.append('preset_id', selectedPreset);
      if (refAudioFile) data.append('ref_audio', refAudioFile, refAudioFile.name);

      const resp = await api.synthesizeStream(data);
      if (!resp.ok) throw new Error('HTTP streaming failed');
      const reader = resp.body?.getReader();
      if (!reader) throw new Error('No readable stream');

      const chunks: BlobPart[] = [];
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        chunks.push(value);
      }
      const blob = new Blob(chunks, { type: 'audio/wav' });
      setAudioUrl(createTrackedUrl(blob));
    } catch (e: any) {
      setError(e?.detail || e.message || 'HTTP streaming failed');
    } finally {
      setSynthesizing(false);
    }
  };

  const selectPreset = async (preset: VoicePreset) => {
    if (selectedPreset === preset.id) {
      setSelectedPreset(null);
      setRefAudioFile(null);
      setRefAudioName('');
      setRefText('');
      if (refAudioUrl) URL.revokeObjectURL(refAudioUrl);
      setRefAudioUrl(null);
      return;
    }
    setSelectedPreset(preset.id);
    setRefText(preset.ref_text);
    setRefAudioName(preset.name);
    try {
      const { blob } = await api.getVoicePresetAudio(preset.id);
      const file = new File([blob], preset.file, { type: 'audio/wav' });
      setRefAudioFile(file);
      if (refAudioUrl) URL.revokeObjectURL(refAudioUrl);
      setRefAudioUrl(createTrackedUrl(blob));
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
        setRefAudioUrl(createTrackedUrl(blob));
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
      const { blob } = await api.synthesize(data);
      setAudioUrl(createTrackedUrl(blob));
    } catch (e: any) { setError(e?.detail || e.message || 'Synthesis failed'); } finally { setSynthesizing(false); }
  };

  useEffect(() => {
    return () => {
      audioUrlsRef.current.forEach(url => URL.revokeObjectURL(url));
    };
  }, []);

  if (!running) return (
    <div className="flex items-center justify-center py-20 text-gray-500 text-sm">
      Start F5-TTS from the Models tab to enable speech synthesis.
    </div>
  );

  return (
    <div className="space-y-4 max-w-3xl mx-auto">
      <div className="rounded-lg border border-gray-800 bg-gray-950 p-5">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-medium text-white">Voice</h3>
          {refAudioName && (
            <button onClick={clearRef} className="text-xs text-gray-500 hover:text-gray-300 transition-colors">Clear</button>
          )}
        </div>

        {presets.length > 0 && (
          <div className="flex flex-wrap gap-1.5 mb-3">
            {presets.map((preset) => (
              <button
                key={preset.id}
                onClick={() => selectPreset(preset)}
                className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                  selectedPreset === preset.id
                    ? 'bg-blue-500/15 text-blue-300 border border-blue-500/30'
                    : 'bg-gray-900 text-gray-400 border border-gray-800 hover:border-gray-700 hover:text-gray-300'
                }`}
              >
                {preset.name}
              </button>
            ))}
          </div>
        )}

        <button
          onClick={() => setShowRefAudio(!showRefAudio)}
          className="flex items-center gap-1.5 text-xs text-gray-500 hover:text-gray-300 transition-colors mb-2"
        >
          <span className={`transition-transform text-[10px] ${showRefAudio ? 'rotate-90' : ''}`}>&#9654;</span>
          Custom reference audio
        </button>

        {showRefAudio && (
          <div className="rounded-lg border border-gray-800 bg-gray-900 p-4 space-y-3 mb-2">
            <div className="flex items-center gap-2">
              <button onClick={recordingRef ? stopRefRecording : startRefRecording} className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${recordingRef ? 'bg-red-600 text-white' : 'bg-gray-800 border border-gray-700 text-gray-300 hover:border-gray-600'}`}>
                <span className={`h-2 w-2 rounded-full ${recordingRef ? 'bg-white animate-pulse' : 'bg-red-400'}`} />
                {recordingRef ? 'Stop' : 'Record'}
              </button>
              <button onClick={() => fileInputRef.current?.click()} className="rounded-md border border-gray-700 bg-gray-800 px-3 py-1.5 text-xs text-gray-300 hover:border-gray-600">Upload</button>
              <input ref={fileInputRef} type="file" accept="audio/*" className="hidden" onChange={handleRefFileUpload} />
            </div>
            {trimmingFile && (
              <AudioTrimmer file={trimmingFile} onUse={handleTrimmedAudio} onCancel={() => setTrimmingFile(null)} />
            )}
            {refAudioUrl && (
              <div className="flex items-center gap-3">
                <span className="text-xs text-gray-500">{refAudioName}</span>
                <audio src={refAudioUrl} controls className="h-7" />
              </div>
            )}
            <input type="text" value={refText} onChange={(e) => setRefText(e.target.value)} placeholder="Reference text for cloning..." className="w-full rounded-md border border-gray-700 bg-gray-800 px-3 py-1.5 text-xs text-gray-300 placeholder-gray-600 focus:border-blue-500 focus:outline-none" />
          </div>
        )}
      </div>

      <div className="rounded-lg border border-gray-800 bg-gray-950 p-5">
        <h3 className="text-sm font-medium text-white mb-3">Text</h3>
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Enter text to synthesize... Use [slow]...[/slow] [fast]...[/fast] [whisper]...[/whisper] [break] [pause:1s]"
          rows={5}
          className="w-full rounded-lg border border-gray-700 bg-gray-800 px-4 py-3 text-sm text-gray-200 placeholder-gray-600 focus:border-blue-500 focus:outline-none resize-none"
        />
        <div className="flex items-center gap-1.5 mt-2">
          {(['slow', 'fast', 'whisper'] as const).map(tag => (
            <button key={tag} onClick={() => setText(t => `${t}[${tag}] [/${tag}]`)} className="rounded-md border border-gray-700 bg-gray-800 px-2 py-1 text-[10px] text-gray-500 hover:text-gray-300 hover:border-gray-600 transition-colors">{tag}</button>
          ))}
          <button onClick={() => setText(t => `${t}[break] `)} className="rounded-md border border-gray-700 bg-gray-800 px-2 py-1 text-[10px] text-gray-500 hover:text-gray-300 hover:border-gray-600 transition-colors">break</button>
          <button onClick={() => setText(t => `${t}[pause:1s] `)} className="rounded-md border border-gray-700 bg-gray-800 px-2 py-1 text-[10px] text-gray-500 hover:text-gray-300 hover:border-gray-600 transition-colors">pause</button>
        </div>

        <div className="flex items-center justify-between mt-4 pt-4 border-t border-gray-800">
          <div className="flex items-center gap-3">
            <label className="text-xs text-gray-500">Speed</label>
            <input type="range" min="0.5" max="2.0" step="0.1" value={speed} onChange={(e) => setSpeed(parseFloat(e.target.value))} className="w-20 accent-blue-500" />
            <span className="text-xs text-gray-500 w-8">{speed}x</span>
          </div>
          <div className="flex items-center gap-2">
            <button onClick={synthesize} disabled={synthesizing || !text.trim()} className="rounded-lg bg-blue-600 px-5 py-2 text-xs font-medium text-white hover:bg-blue-500 disabled:opacity-50 transition-colors">
              {synthesizing ? 'Synthesizing...' : 'Generate'}
            </button>
            <button onClick={synthesizeStream} disabled={streaming || !text.trim()} className="rounded-lg bg-cyan-600 px-4 py-2 text-xs font-medium text-white hover:bg-cyan-500 disabled:opacity-50 transition-colors" title="WebSocket streaming (incremental)">
              {streaming ? streamProgress || 'Streaming...' : 'Stream'}
            </button>
            <button onClick={synthesizeHTTPStream} disabled={synthesizing || !text.trim()} className="rounded-lg border border-cyan-600 px-3 py-2 text-xs font-medium text-cyan-400 hover:bg-cyan-600/10 disabled:opacity-50 transition-colors" title="HTTP streaming (accumulates then plays)">
              HTTP
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-red-500/30 bg-red-500/5 p-4 text-xs text-red-400">{error}</div>
      )}

      {audioUrl && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-4">
          <h3 className="text-xs font-medium text-emerald-400/70 uppercase tracking-wide mb-2">Generated Audio</h3>
          <div className="flex items-center gap-3">
            <audio src={audioUrl} controls className="flex-1 h-9" />
            <a href={audioUrl} download="speech.wav" className="rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-xs text-gray-300 hover:border-gray-600 transition-colors">Save</a>
          </div>
          {ambientTracks.length > 0 && (
            <div className="mt-3 pt-3 border-t border-emerald-500/10">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-[10px] text-gray-500 uppercase tracking-wide font-medium">Ambient</span>
                <select value={selectedAmbient} onChange={e => setSelectedAmbient(e.target.value)} className="rounded-md border border-gray-700 bg-gray-800 px-2 py-1 text-xs text-gray-300 focus:outline-none">
                  <option value="">None</option>
                  {ambientTracks.map(t => <option key={t.id} value={t.id}>{t.name} ({t.duration_seconds}s)</option>)}
                </select>
                <div className="flex items-center gap-1">
                  <input type="range" min="0" max="1" step="0.05" value={bgVolume} onChange={e => setBgVolume(parseFloat(e.target.value))} className="w-14 accent-yellow-500" />
                  <span className="text-[10px] text-gray-500 w-6">{bgVolume.toFixed(1)}</span>
                </div>
                <label className="flex items-center gap-1 text-[10px] text-gray-500 cursor-pointer">
                  <input type="checkbox" checked={ducking} onChange={e => setDucking(e.target.checked)} className="accent-yellow-500" />
                  Duck
                </label>
                <button onClick={mixWithAmbient} disabled={!selectedAmbient || mixing} className="rounded-md bg-yellow-600 px-2.5 py-1 text-[10px] font-medium text-white hover:bg-yellow-500 disabled:opacity-50">
                  {mixing ? 'Mixing...' : 'Mix'}
                </button>
              </div>
              {mixedUrl && (
                <div className="flex items-center gap-2 mt-2">
                  <audio src={mixedUrl} controls className="flex-1 h-7" />
                  <a href={mixedUrl} download="mixed.wav" className="text-[10px] text-yellow-400 hover:text-yellow-300">Save</a>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      <div className="rounded-lg border border-gray-800 bg-gray-950 p-5">
        <button onClick={() => setShowAdvanced(!showAdvanced)} className="flex items-center justify-between w-full text-xs font-medium text-gray-400 uppercase tracking-wide">
          <span>Advanced Settings</span>
          <span className={`transition-transform ${showAdvanced ? 'rotate-180' : ''}`}>&#9660;</span>
        </button>
        {showAdvanced && (
          <div className="grid grid-cols-2 gap-4 mt-4">
            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="text-xs text-gray-500">CFG Strength</label>
                <span className="text-xs text-gray-600">{cfgStrength}</span>
              </div>
              <input type="range" min="0.5" max="5.0" step="0.1" value={cfgStrength} onChange={(e) => setCfgStrength(parseFloat(e.target.value))} className="w-full accent-blue-500 h-1.5" />
              <div className="flex justify-between text-[10px] text-gray-600 mt-0.5"><span>Generic</span><span>Clone</span></div>
            </div>
            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="text-xs text-gray-500">Quality Steps</label>
                <span className="text-xs text-gray-600">{nfeStep}</span>
              </div>
              <input type="range" min="8" max="64" step="4" value={nfeStep} onChange={(e) => setNfeStep(parseInt(e.target.value))} className="w-full accent-blue-500 h-1.5" />
              <div className="flex justify-between text-[10px] text-gray-600 mt-0.5"><span>Fast</span><span>Quality</span></div>
            </div>
            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="text-xs text-gray-500">Variation</label>
                <span className="text-xs text-gray-600">{swayCoef}</span>
              </div>
              <input type="range" min="-1.0" max="1.0" step="0.1" value={swayCoef} onChange={(e) => setSwayCoef(parseFloat(e.target.value))} className="w-full accent-blue-500 h-1.5" />
              <div className="flex justify-between text-[10px] text-gray-600 mt-0.5"><span>Consistent</span><span>Random</span></div>
            </div>
            <div>
              <label className="text-xs text-gray-500 block mb-1">Seed</label>
              <input type="text" value={seed} onChange={(e) => setSeed(e.target.value)} placeholder="Random" className="w-full rounded-md border border-gray-700 bg-gray-800 px-3 py-1.5 text-xs text-gray-300 placeholder-gray-600 focus:border-blue-500 focus:outline-none" />
            </div>
            <div>
              <label className="flex items-center gap-2 text-xs text-gray-400 cursor-pointer">
                <input type="checkbox" checked={removeSilence} onChange={(e) => setRemoveSilence(e.target.checked)} className="accent-blue-500" />
                Remove silence
              </label>
            </div>
            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="text-xs text-gray-500">Crossfade</label>
                <span className="text-xs text-gray-600">{crossFade}s</span>
              </div>
              <input type="range" min="0" max="1.0" step="0.05" value={crossFade} onChange={(e) => setCrossFade(parseFloat(e.target.value))} className="w-full accent-blue-500 h-1.5" />
              <div className="flex justify-between text-[10px] text-gray-600 mt-0.5"><span>None</span><span>Smooth</span></div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function MarkupTab({ running, presets }: { running: boolean; presets: VoicePreset[] }) {
  const [text, setText] = useState('');
  const [presetId, setPresetId] = useState('');
  const [generating, setGenerating] = useState(false);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [error, setError] = useState('');
  const audioUrlsRef = useRef<string[]>([]);

  const createTrackedUrl = (blob: Blob): string => {
    const url = URL.createObjectURL(blob);
    audioUrlsRef.current.push(url);
    return url;
  };

  useEffect(() => {
    return () => { audioUrlsRef.current.forEach(url => URL.revokeObjectURL(url)); };
  }, []);

  const generate = async () => {
    if (!text.trim() || !running) return;
    setGenerating(true);
    setError('');
    if (audioUrl) URL.revokeObjectURL(audioUrl);
    setAudioUrl(null);
    try {
      const fd = new FormData();
      fd.append('text', text);
      if (presetId) fd.append('preset_id', presetId);
      const { blob } = await api.synthesizeMarkup(fd);
      setAudioUrl(createTrackedUrl(blob));
    } catch (e: any) {
      setError(e?.detail || e.message || 'Markup synthesis failed');
    } finally {
      setGenerating(false);
    }
  };

  const insertTag = (tag: string) => {
    setText(t => `${t}${tag} `);
  };

  if (!running) {
    return <div className="flex flex-1 items-center justify-center text-gray-500 text-sm">Start F5-TTS to use markup synthesis.</div>;
  }

  return (
    <div className="flex-1 flex flex-col gap-3">
      <h3 className="text-xs font-medium text-gray-400 uppercase tracking-wide">Markup Synthesis</h3>
      <p className="text-[10px] text-gray-600">Use control tags to adjust pacing, emphasis, and timing in your text.</p>

      {/* Preset selector */}
      {presets.length > 0 && (
        <div className="flex flex-wrap gap-1.5 items-center">
          <span className="text-[10px] text-gray-500">Voice:</span>
          <button onClick={() => setPresetId('')} className={`rounded border px-2 py-0.5 text-[10px] transition-colors ${!presetId ? 'border-gray-500 bg-gray-700 text-gray-200' : 'border-gray-700 bg-gray-800 text-gray-500 hover:border-gray-600'}`}>
            Default
          </button>
          {presets.map(p => (
            <button key={p.id} onClick={() => setPresetId(p.id)} className={`rounded border px-2 py-0.5 text-[10px] transition-colors ${presetId === p.id ? 'border-blue-500 bg-blue-500/10 text-blue-300' : 'border-gray-700 bg-gray-800 text-gray-500 hover:border-gray-600'}`}>
              {p.name}
            </button>
          ))}
        </div>
      )}

      {/* Markup editor */}
      <textarea
        value={text}
        onChange={e => setText(e.target.value)}
        placeholder={"Hello! <pause 0.5s> Welcome to the demo.\n<speed 0.8>This part is spoken more slowly.</speed>\n<emphasis>This is important!</emphasis>"}
        rows={8}
        className="w-full rounded-lg border border-gray-700 bg-gray-900 px-3 py-2 text-xs font-mono placeholder-gray-600 focus:border-indigo-500 focus:outline-none resize-none flex-1"
      />

      {/* Quick-insert tags */}
      <div className="flex items-center gap-1.5 flex-wrap">
        <span className="text-[10px] text-gray-500">Insert:</span>
        <button onClick={() => insertTag('<pause 0.5s>')} className="rounded-md border border-gray-700 bg-gray-800 px-2 py-0.5 text-[10px] text-gray-500 hover:text-gray-300 hover:border-gray-600">&lt;pause&gt;</button>
        <button onClick={() => insertTag('<speed 0.8>...</speed>')} className="rounded-md border border-gray-700 bg-gray-800 px-2 py-0.5 text-[10px] text-gray-500 hover:text-gray-300 hover:border-gray-600">&lt;speed&gt;</button>
        <button onClick={() => insertTag('<emphasis>...</emphasis>')} className="rounded-md border border-gray-700 bg-gray-800 px-2 py-0.5 text-[10px] text-gray-500 hover:text-gray-300 hover:border-gray-600">&lt;emphasis&gt;</button>
        <button onClick={() => insertTag('<silence 1s>')} className="rounded-md border border-gray-700 bg-gray-800 px-2 py-0.5 text-[10px] text-gray-500 hover:text-gray-300 hover:border-gray-600">&lt;silence&gt;</button>
      </div>

      {/* Controls */}
      <div className="flex items-center gap-3">
        <button onClick={generate} disabled={generating || !text.trim()} className="rounded bg-indigo-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50">
          {generating ? 'Synthesizing...' : 'Synthesize with Markup'}
        </button>
      </div>

      {error && <div className="rounded border border-red-500/30 bg-red-500/5 p-2 text-xs text-red-400">{error}</div>}

      {/* Output */}
      {audioUrl && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3 flex items-center gap-3">
          <audio src={audioUrl} controls className="flex-1 h-8" />
          <a href={audioUrl} download="markup_speech.wav" className="rounded px-2 py-1 text-xs bg-gray-800 border border-gray-700 hover:border-gray-600">Save</a>
        </div>
      )}
    </div>
  );
}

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

  const audioUrlsRef = useRef<string[]>([]);
  const createTrackedUrl = (blob: Blob): string => {
    const url = URL.createObjectURL(blob);
    audioUrlsRef.current.push(url);
    return url;
  };

  const startRecording = useCallback(async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream, { mimeType: 'audio/webm' });
      chunksRef.current = [];
      recorder.ondataavailable = (e) => chunksRef.current.push(e.data);
      recorder.onstop = () => {
        const blob = new Blob(chunksRef.current, { type: 'audio/webm' });
        if (audioUrl) URL.revokeObjectURL(audioUrl);
        setAudioUrl(createTrackedUrl(blob));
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
    setAudioUrl(createTrackedUrl(file));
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
      const result = await api.transcribe(data);
      setResult(result as any);
    } catch (e: any) { setError(e?.detail || e.message || 'Transcription failed'); } finally { setTranscribing(false); }
  };

  useEffect(() => {
    return () => {
      audioUrlsRef.current.forEach(url => URL.revokeObjectURL(url));
    };
  }, []);

  if (!running) return <div className="flex items-center justify-center py-12 text-gray-500 text-sm">Start Whisper STT from the Models tab to enable transcription.</div>;

  return (
    <div className="space-y-4">
      <div className="rounded-lg border border-gray-800 bg-gray-900 p-4">
        <h3 className="text-xs font-medium text-gray-400 uppercase tracking-wide mb-3">Audio Input</h3>
        <div className="flex items-center gap-3">
          <button onClick={recording ? stopRecording : startRecording} className={`flex items-center gap-1.5 rounded-md px-3 py-2 text-xs font-medium transition-colors ${recording ? 'bg-red-600 text-white' : 'bg-gray-800 border border-gray-700 text-gray-200 hover:border-gray-600'}`}>
            <div className={`h-2 w-2 rounded-full ${recording ? 'bg-white animate-pulse' : 'bg-red-400'}`} />{recording ? 'Stop' : 'Record'}
          </button>
          <span className="text-gray-600 text-xs">or</span>
          <button onClick={() => fileInputRef.current?.click()} className="rounded-md border border-gray-700 bg-gray-800 px-3 py-2 text-xs text-gray-200 hover:border-gray-600">Upload</button>
          <input ref={fileInputRef} type="file" accept="audio/*" className="hidden" onChange={handleFileUpload} />
          {recording && <span className="text-red-400 text-xs animate-pulse">Recording...</span>}
        </div>
        {audioUrl && (
          <div className="flex items-center gap-3 mt-3">
            <audio src={audioUrl} controls className="flex-1 h-9" />
            <button onClick={transcribe} disabled={transcribing} className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-medium text-white hover:bg-blue-500 disabled:opacity-50">{transcribing ? 'Working...' : 'Transcribe'}</button>
          </div>
        )}
      </div>
      <div className="rounded-lg border border-gray-800 bg-gray-900 p-4">
        <h3 className="text-xs font-medium text-gray-400 uppercase tracking-wide mb-2">Result</h3>
        {error && <div className="text-xs text-red-400 mb-2">{error}</div>}
        {result ? (
          <div>
            <div className="flex items-center gap-3 text-xs text-gray-500 mb-2"><span>{result.language}</span><span>{result.duration.toFixed(1)}s</span></div>
            <p className="text-sm leading-relaxed text-gray-200">{result.text}</p>
            <button onClick={() => navigator.clipboard.writeText(result.text)} className="mt-3 rounded-md px-3 py-1.5 text-xs bg-gray-800 border border-gray-700 hover:border-gray-600 text-gray-300">Copy</button>
          </div>
        ) : <div className="py-8 text-center text-gray-600 text-xs">Transcription will appear here</div>}
      </div>
    </div>
  );
}
