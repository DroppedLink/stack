import { useState, useEffect, useRef } from 'react';
import { api } from '../api';
import type { VoicePreset } from '../types';

interface BatchJob {
  id: string;
  status: string;
  total: number;
  completed: number;
  error: string | null;
}

export function BatchGeneration({ ttsRunning, presets }: { ttsRunning: boolean; presets: VoicePreset[] }) {
  const [texts, setTexts] = useState('');
  const [presetId, setPresetId] = useState<string>('');
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<BatchJob | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [starting, setStarting] = useState(false);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    return () => { if (pollRef.current) clearInterval(pollRef.current); };
  }, []);

  const startBatch = async () => {
    if (!texts.trim() || !ttsRunning) return;
    setStarting(true);
    try {
      const lines = texts.split('\n').map(l => l.trim()).filter(Boolean);
      const resp = await fetch('/api/v1/voice/batch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          texts: lines,
          preset_id: presetId || null,
        }),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({ detail: 'Failed' }));
        throw new Error(err.detail || 'Failed');
      }
      const data = await resp.json();
      setJobId(data.job_id);

      // Poll for status
      pollRef.current = setInterval(async () => {
        try {
          const statusResp = await fetch(`/api/v1/voice/batch/${data.job_id}`);
          const statusData = await statusResp.json();
          setJob(statusData);
          if (statusData.status === 'completed' || statusData.status === 'failed') {
            if (pollRef.current) clearInterval(pollRef.current);
          }
        } catch {}
      }, 2000);
    } catch (e: any) {
      alert(e.message || 'Failed to start batch');
    } finally {
      setStarting(false);
    }
  };

  const download = async () => {
    if (!jobId || !job || job.status !== 'completed') return;
    setDownloading(true);
    try {
      const resp = await fetch(`/api/v1/voice/batch/${jobId}/download`);
      if (!resp.ok) throw new Error('Download failed');
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `batch_${jobId}.zip`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e: any) {
      alert(e.message);
    } finally {
      setDownloading(false);
    }
  };

  const reset = () => {
    if (pollRef.current) clearInterval(pollRef.current);
    setJobId(null);
    setJob(null);
    setTexts('');
  };

  if (!ttsRunning) {
    return <div className="flex flex-1 items-center justify-center text-gray-500 text-sm">Start F5-TTS to use batch generation.</div>;
  }

  return (
    <div className="flex-1 flex flex-col gap-3">
      <h3 className="text-xs font-medium text-gray-400 uppercase tracking-wide">Batch Generation</h3>
      <p className="text-[10px] text-gray-600">Enter one line of text per output file. All lines will be generated with the same voice preset.</p>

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

      {/* Text input */}
      <textarea
        value={texts}
        onChange={e => setTexts(e.target.value)}
        placeholder={"Line 1: First sentence to generate\nLine 2: Second sentence\nLine 3: Third sentence"}
        rows={8}
        disabled={!!jobId}
        className="w-full rounded-lg border border-gray-700 bg-gray-900 px-3 py-2 text-xs font-mono placeholder-gray-600 focus:border-indigo-500 focus:outline-none resize-none flex-1 disabled:opacity-50"
      />

      {/* Controls */}
      <div className="flex items-center gap-3">
        {!jobId ? (
          <>
            <button onClick={startBatch} disabled={starting || !texts.trim()} className="rounded bg-indigo-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50">
              {starting ? 'Starting...' : `Generate ${texts.split('\n').filter(l => l.trim()).length} Clips`}
            </button>
            <span className="text-[10px] text-gray-600">{texts.split('\n').filter(l => l.trim()).length} lines</span>
          </>
        ) : (
          <>
            {job && (
              <div className="flex items-center gap-3 flex-1">
                {job.status === 'running' && (
                  <>
                    <div className="flex-1 h-1.5 bg-gray-800 rounded-full overflow-hidden">
                      <div className="h-full bg-indigo-500 rounded-full transition-all" style={{ width: `${(job.completed / job.total) * 100}%` }} />
                    </div>
                    <span className="text-xs text-gray-400">{job.completed}/{job.total}</span>
                  </>
                )}
                {job.status === 'completed' && (
                  <span className="text-xs text-emerald-400">Completed — {job.total} clips generated</span>
                )}
                {job.status === 'failed' && (
                  <span className="text-xs text-red-400">Failed: {job.error}</span>
                )}
              </div>
            )}
            {job?.status === 'completed' && (
              <button onClick={download} disabled={downloading} className="rounded bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500 disabled:opacity-50">
                {downloading ? 'Downloading...' : 'Download ZIP'}
              </button>
            )}
            <button onClick={reset} className="text-xs text-gray-500 hover:text-gray-300">New Batch</button>
          </>
        )}
      </div>
    </div>
  );
}
