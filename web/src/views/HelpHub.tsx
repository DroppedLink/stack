import { useState } from 'react';
import { HelpVoice } from './HelpVoice';
import { HelpMusic } from './HelpMusic';
import { HelpImage } from './HelpImage';
import { HelpLLM } from './HelpLLM';

type Section = 'hub' | 'voice' | 'music' | 'image' | 'llm';

const sections: { key: Section; title: string; desc: string; icon: string; color: string; tag: string }[] = [
  {
    key: 'voice',
    title: 'Voice',
    desc: 'Speech-to-text (Whisper), text-to-speech (F5-TTS), voice cloning, presets, batch synthesis, dialogue generation, and streaming.',
    icon: 'mic',
    color: 'from-amber-500/20 to-orange-500/10 border-amber-500/30',
    tag: 'STT + TTS',
  },
  {
    key: 'music',
    title: 'Music',
    desc: 'Text-to-music generation (ACE-Step 1.5), cover generation, track separation, vocal-to-BGM, and repaint workflows.',
    icon: 'music',
    color: 'from-violet-500/20 to-purple-500/10 border-violet-500/30',
    tag: 'ACE-Step',
  },
  {
    key: 'image',
    title: 'Image',
    desc: 'Image generation models (Flux, SDXL) managed via Stack. Start/stop lifecycle, Diffusers backend, and inference endpoints.',
    icon: 'image',
    color: 'from-pink-500/20 to-rose-500/10 border-pink-500/30',
    tag: 'Diffusers',
  },
  {
    key: 'llm',
    title: 'LLM',
    desc: 'Large language models served via vLLM with OpenAI-compatible chat/completion APIs. Memory-managed model lifecycle.',
    icon: 'brain',
    color: 'from-blue-500/20 to-cyan-500/10 border-blue-500/30',
    tag: 'vLLM',
  },
];

const iconPaths: Record<string, string> = {
  mic: 'M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3ZM5 10a1 1 0 0 0-2 0 9 9 0 0 0 8 8.94V22h2v-3.06A9 9 0 0 0 21 10a1 1 0 1 0-2 0 7 7 0 0 1-14 0Z',
  music: 'M9 18V5l12-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0Zm12-2a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  image: 'M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm0 0 10 6-10 6',
  brain: 'M12 2a7 7 0 0 0-4.6 12.3A4.98 4.98 0 0 0 7 16.5V18a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2v-1.5c0-1.5-.6-2.8-1.4-3.7A7 7 0 0 0 12 2ZM9 21h6',
};

export function HelpHub() {
  const [section, setSection] = useState<Section>('hub');

  const goBack = () => setSection('hub');

  if (section === 'voice') return <HelpVoice onBack={goBack} />;
  if (section === 'music') return <HelpMusic onBack={goBack} />;
  if (section === 'image') return <HelpImage onBack={goBack} />;
  if (section === 'llm') return <HelpLLM onBack={goBack} />;

  return (
    <div className="mx-auto max-w-4xl space-y-8">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">API Reference</h1>
        <p className="mt-1 text-sm text-gray-400">
          Service documentation and integration guides. Each page contains enough detail for an AI agent or developer to build against these APIs.
        </p>
      </div>

      <div className="grid grid-cols-2 gap-4">
        {sections.map((s) => (
          <button
            key={s.key}
            onClick={() => setSection(s.key)}
            className={`group relative overflow-hidden rounded-xl border bg-gradient-to-br p-6 text-left transition-all hover:scale-[1.02] hover:shadow-lg hover:shadow-black/20 ${s.color}`}
          >
            <div className="flex items-start justify-between">
              <svg
                className="h-6 w-6 text-gray-400 transition-colors group-hover:text-gray-200"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={1.5}
              >
                <path strokeLinecap="round" strokeLinejoin="round" d={iconPaths[s.icon]} />
              </svg>
              <span className="rounded-full bg-white/5 px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-widest text-gray-500">
                {s.tag}
              </span>
            </div>
            <h2 className="mt-4 text-lg font-semibold">{s.title}</h2>
            <p className="mt-1.5 text-sm leading-relaxed text-gray-400">{s.desc}</p>
            <div className="mt-4 text-xs font-medium text-gray-500 transition-colors group-hover:text-gray-300">
              View reference &rarr;
            </div>
          </button>
        ))}
      </div>

      <div className="rounded-lg border border-gray-200 dark:border-gray-800 bg-gray-50 dark:bg-gray-900/50 p-4">
        <h3 className="text-xs font-medium uppercase tracking-wider text-gray-500">Base URL</h3>
        <code className="mt-1 block text-sm text-blue-400">http://localhost:8080</code>
        <p className="mt-2 text-xs text-gray-500">
          All endpoints below are prefixed with <code className="text-gray-400">/api/v1</code>. Authentication uses a Bearer token for external endpoints.
        </p>
      </div>
    </div>
  );
}
