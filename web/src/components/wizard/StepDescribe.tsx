import { useState } from 'react';

interface Props {
  prompt: string;
  negativePrompt: string;
  onPromptChange: (prompt: string) => void;
  onNegativePromptChange: (np: string) => void;
  onNext: () => void;
}

const PROMPT_IDEAS = [
  { label: '🏔️ Landscape', prompt: 'A breathtaking mountain landscape at golden hour, dramatic clouds, oil painting style' },
  { label: '👤 Portrait', prompt: 'A cinematic portrait of a person, soft studio lighting, shallow depth of field' },
  { label: '🎨 Abstract', prompt: 'Abstract digital art, vibrant swirling colors, geometric shapes, futuristic' },
  { label: '🏠 Architecture', prompt: 'Modern architectural masterpiece, clean lines, dramatic perspective, golden hour' },
  { label: '🎭 Character', prompt: 'A fantasy character, detailed armor, magical aura, dramatic lighting' },
  { label: '🌸 Still Life', prompt: 'A beautiful still life arrangement, soft natural light, painterly style' },
];

export function StepDescribe({ prompt, negativePrompt, onPromptChange, onNegativePromptChange, onNext }: Props) {
  const [showNegative, setShowNegative] = useState(false);

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <div className="text-center space-y-1">
        <h2 className="text-lg font-semibold text-gray-800 dark:text-gray-200">Describe Your Image</h2>
        <p className="text-xs text-gray-500 dark:text-gray-400">Tell the AI what you want to create. Be specific about style, lighting, and composition.</p>
      </div>

      <textarea
        value={prompt}
        onChange={(e) => onPromptChange(e.target.value)}
        placeholder="A majestic mountain landscape at sunset, oil painting style with dramatic lighting..."
        rows={5}
        autoFocus
        className="w-full rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-4 py-3 text-sm text-gray-900 dark:text-gray-200 placeholder-gray-400 dark:placeholder-gray-500 focus:border-pink-500 focus:outline-none resize-none"
        onKeyDown={(e) => {
          if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
            e.preventDefault();
            onNext();
          }
        }}
      />

      {/* Negative prompt toggle */}
      <div>
        <button
          onClick={() => setShowNegative(!showNegative)}
          className="text-xs text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300 transition-colors"
        >
          {showNegative ? 'Hide' : 'Show'} negative prompt...
        </button>
        {showNegative && (
          <textarea
            value={negativePrompt}
            onChange={(e) => onNegativePromptChange(e.target.value)}
            placeholder="blurry, low quality, distorted, watermark, text..."
            rows={2}
            className="mt-1 w-full rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-3 py-2 text-xs text-gray-900 dark:text-gray-300 placeholder-gray-400 dark:placeholder-gray-500 focus:border-pink-500 focus:outline-none resize-none"
          />
        )}
      </div>

      {/* Prompt ideas */}
      <div className="space-y-2">
        <span className="text-[10px] uppercase tracking-wider text-gray-400 dark:text-gray-500">Need inspiration?</span>
        <div className="flex flex-wrap gap-1.5">
          {PROMPT_IDEAS.map((idea) => (
            <button
              key={idea.label}
              onClick={() => onPromptChange(idea.prompt)}
              className="rounded-full border border-gray-200 dark:border-gray-700 px-2.5 py-1 text-[11px] text-gray-500 dark:text-gray-400 hover:border-pink-300 dark:hover:border-pink-700 hover:text-pink-600 dark:hover:text-pink-400 hover:bg-pink-50 dark:hover:bg-pink-900/20 transition-colors"
            >
              {idea.label}
            </button>
          ))}
        </div>
      </div>

      {/* Next button */}
      <div className="flex justify-end pt-2">
        <button
          onClick={onNext}
          disabled={!prompt.trim()}
          className="rounded-lg bg-pink-600 px-5 py-2 text-sm font-medium text-white hover:bg-pink-500 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
        >
          Next: Choose Style →
        </button>
      </div>
    </div>
  );
}
