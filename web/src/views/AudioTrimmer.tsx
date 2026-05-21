import { useEffect, useRef, useState } from 'react';
import WaveSurfer from 'wavesurfer.js';
import Regions from 'wavesurfer.js/dist/plugins/regions.js';

interface AudioTrimmerProps {
  file: File;
  onUse: (trimmedFile: File, trimmedUrl: string) => void;
  onCancel: () => void;
}

export function AudioTrimmer({ file, onUse, onCancel }: AudioTrimmerProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const wsRef = useRef<WaveSurfer | null>(null);
  const regionsRef = useRef<Regions | null>(null);
  const [_loading, setLoading] = useState(true);
  const [playing, setPlaying] = useState(false);
  const [duration, setDuration] = useState(0);
  const [regionStart, setRegionStart] = useState(0);
  const [regionEnd, setRegionEnd] = useState(0);
  const [trimming, setTrimming] = useState(false);
  const audioBufferRef = useRef<AudioBuffer | null>(null);

  useEffect(() => {
    if (!containerRef.current) return;

    const regions = Regions.create();
    regionsRef.current = regions;

    const ws = WaveSurfer.create({
      container: containerRef.current,
      waveColor: '#6366f1',
      progressColor: '#818cf8',
      cursorColor: '#c4b5fd',
      height: 80,
      barWidth: 2,
      barGap: 1,
      barRadius: 2,
      plugins: [regions],
    });
    wsRef.current = ws;

    ws.on('ready', () => {
      const dur = ws.getDuration();
      setDuration(dur);
      const end = Math.min(12, dur);
      setRegionStart(0);
      setRegionEnd(end);
      regions.addRegion({
        start: 0,
        end,
        color: 'rgba(99,102,241,0.15)',
        drag: true,
        resize: true,
      });
      setLoading(false);
    });

    ws.on('finish', () => setPlaying(false));

    // Track region updates
    regions.on('region-updated', (region: any) => {
      setRegionStart(region.start);
      setRegionEnd(region.end);
    });

    // Decode audio buffer for trimming
    file.arrayBuffer().then((buf) => {
      new AudioContext().decodeAudioData(buf).then((audioBuffer) => {
        audioBufferRef.current = audioBuffer;
      }).catch(() => {});
    });

    ws.loadBlob(file);

    return () => { ws.destroy(); };
  }, [file]);

  const togglePlay = () => {
    if (!wsRef.current || !regionsRef.current) return;
    if (playing) {
      wsRef.current.pause();
      setPlaying(false);
    } else {
      const rs = regionsRef.current.getRegions();
      if (rs.length > 0) {
        rs[0].play();
      } else {
        wsRef.current.play();
      }
      setPlaying(true);
    }
  };

  const trimAndUse = async () => {
    if (!audioBufferRef.current) return;
    setTrimming(true);

    try {
      const buffer = audioBufferRef.current;
      const sr = buffer.sampleRate;
      const startSample = Math.max(0, Math.floor(regionStart * sr));
      const endSample = Math.min(buffer.length, Math.floor(regionEnd * sr));
      const length = endSample - startSample;

      const ctx = new OfflineAudioContext(buffer.numberOfChannels, length, sr);
      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.connect(ctx.destination);
      source.start(0, regionStart, regionEnd - regionStart);

      const rendered = await ctx.startRendering();
      const wavBlob = encodeWav(rendered);
      const trimmedFile = new File([wavBlob], `trimmed_${file.name}`, { type: 'audio/wav' });
      const trimmedUrl = URL.createObjectURL(wavBlob);
      onUse(trimmedFile, trimmedUrl);
    } catch (e) {
      console.error('Trim failed:', e);
    } finally {
      setTrimming(false);
    }
  };

  const useFull = () => {
    const url = URL.createObjectURL(file);
    onUse(file, url);
  };

  const fmt = (s: number) => {
    const m = Math.floor(s / 60);
    const sec = (s % 60).toFixed(1);
    return `${m}:${sec.padStart(4, '0')}`;
  };

  return (
    <div className="rounded-lg border border-indigo-500/30 bg-indigo-500/5 p-4 space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="text-xs font-medium text-indigo-400 uppercase tracking-wide">Trim Audio</h3>
        <span className="text-[10px] text-gray-500">{file.name} ({fmt(duration)})</span>
      </div>

      <div ref={containerRef} className="rounded bg-gray-900/50 overflow-hidden" />

      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <button onClick={togglePlay} className="rounded bg-gray-800 border border-gray-700 px-3 py-1.5 text-xs text-gray-200 hover:border-gray-600">
            {playing ? 'Pause' : 'Play Selection'}
          </button>
          <span className="text-[10px] text-gray-500">
            {fmt(regionStart)} → {fmt(regionEnd)} ({fmt(regionEnd - regionStart)})
          </span>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={useFull} className="rounded border border-gray-700 bg-gray-800 px-3 py-1.5 text-xs text-gray-400 hover:text-gray-200 hover:border-gray-600">
            Use Full
          </button>
          <button onClick={trimAndUse} disabled={trimming} className="rounded bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50">
            {trimming ? 'Trimming...' : 'Use Trimmed'}
          </button>
          <button onClick={onCancel} className="text-xs text-gray-500 hover:text-gray-300">Cancel</button>
        </div>
      </div>

      <p className="text-[10px] text-gray-600">Drag the highlighted region or its edges to select a clip. 5-15 seconds is ideal for voice cloning.</p>
    </div>
  );
}

function encodeWav(buffer: AudioBuffer): Blob {
  const numChannels = buffer.numberOfChannels;
  const sampleRate = buffer.sampleRate;
  const length = buffer.length;
  const bytesPerSample = 2;
  const blockAlign = numChannels * bytesPerSample;
  const dataSize = length * blockAlign;
  const headerSize = 44;
  const totalSize = headerSize + dataSize;

  const arrayBuffer = new ArrayBuffer(totalSize);
  const view = new DataView(arrayBuffer);

  writeString(view, 0, 'RIFF');
  view.setUint32(4, totalSize - 8, true);
  writeString(view, 8, 'WAVE');
  writeString(view, 12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, numChannels, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * blockAlign, true);
  view.setUint16(32, blockAlign, true);
  view.setUint16(34, bytesPerSample * 8, true);
  writeString(view, 36, 'data');
  view.setUint32(40, dataSize, true);

  const channels: Float32Array[] = [];
  for (let i = 0; i < numChannels; i++) channels.push(buffer.getChannelData(i));

  let offset = headerSize;
  for (let i = 0; i < length; i++) {
    for (let ch = 0; ch < numChannels; ch++) {
      const sample = Math.max(-1, Math.min(1, channels[ch][i]));
      view.setInt16(offset, sample < 0 ? sample * 0x8000 : sample * 0x7FFF, true);
      offset += 2;
    }
  }

  return new Blob([arrayBuffer], { type: 'audio/wav' });
}

function writeString(view: DataView, offset: number, str: string) {
  for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i));
}
