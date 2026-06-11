interface Props {
  width: number;
  height: number;
  qualitySteps: number;
  guidanceScale: number;
  numImages: number;
  onDimensionsChange: (w: number, h: number) => void;
  onStepsChange: (steps: number) => void;
  onGuidanceChange: (g: number) => void;
  onNumImagesChange: (n: number) => void;
  onBack: () => void;
  onNext: () => void;
}

const ASPECT_PRESETS = [
  { label: 'Square', ratio: '1:1', width: 1024, height: 1024 },
  { label: 'Portrait', ratio: '3:4', width: 768, height: 1024 },
  { label: 'Landscape', ratio: '4:3', width: 1024, height: 768 },
  { label: 'Widescreen', ratio: '16:9', width: 1344, height: 768 },
  { label: 'Tall', ratio: '9:16', width: 768, height: 1344 },
];

const QUALITY_PRESETS = [
  { label: 'Draft', steps: 4, desc: 'Fast preview', est: '~6s' },
  { label: 'Standard', steps: 8, desc: 'Recommended', est: '~12s' },
  { label: 'High', steps: 12, desc: 'More detail', est: '~18s' },
  { label: 'Ultra', steps: 20, desc: 'Maximum quality', est: '~30s' },
];

export function StepCompose({
  width, height, qualitySteps, guidanceScale, numImages,
  onDimensionsChange, onStepsChange, onGuidanceChange, onNumImagesChange,
  onBack, onNext,
}: Props) {
  const activePreset = ASPECT_PRESETS.find(p => p.width === width && p.height === height);
  const activeQuality = QUALITY_PRESETS.find(q => q.steps === qualitySteps) || QUALITY_PRESETS[1];

  // Scale factor for visual aspect ratio rectangles (max 48px on longest side)
  const maxDim = 48;
  const scale = maxDim / Math.max(width, height);

  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <div className="text-center space-y-1">
        <h2 className="text-lg font-semibold text-gray-800 dark:text-gray-200">Composition & Quality</h2>
        <p className="text-xs text-gray-500 dark:text-gray-400">Choose the aspect ratio and quality level for your image.</p>
      </div>

      {/* Aspect Ratio Picker */}
      <div className="space-y-2">
        <label className="text-xs font-medium text-gray-600 dark:text-gray-400 uppercase tracking-wide">Aspect Ratio</label>
        <div className="flex gap-3 justify-center">
          {ASPECT_PRESETS.map((preset) => {
            const isActive = activePreset?.label === preset.label;
            const pw = Math.round(preset.width * scale);
            const ph = Math.round(preset.height * scale);
            return (
              <button
                key={preset.label}
                onClick={() => onDimensionsChange(preset.width, preset.height)}
                className={`flex flex-col items-center gap-1.5 rounded-lg border p-3 transition-colors min-w-[72px] ${
                  isActive
                    ? 'border-pink-500 bg-pink-50 dark:bg-pink-900/20 ring-1 ring-pink-500/30'
                    : 'border-gray-200 dark:border-gray-700 hover:border-gray-300 dark:hover:border-gray-600'
                }`}
              >
                <div
                  className={`rounded-sm border-2 ${isActive ? 'border-pink-500 bg-pink-100 dark:bg-pink-800/40' : 'border-gray-300 dark:border-gray-600 bg-gray-50 dark:bg-gray-700'}`}
                  style={{ width: `${pw}px`, height: `${ph}px` }}
                />
                <span className={`text-[10px] font-medium ${isActive ? 'text-pink-700 dark:text-pink-300' : 'text-gray-500 dark:text-gray-400'}`}>
                  {preset.label}
                </span>
                <span className="text-[9px] text-gray-400 dark:text-gray-500">{preset.width}×{preset.height}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Quality Slider */}
      <div className="space-y-2">
        <label className="text-xs font-medium text-gray-600 dark:text-gray-400 uppercase tracking-wide">Quality</label>
        <div className="grid grid-cols-4 gap-2">
          {QUALITY_PRESETS.map((q) => (
            <button
              key={q.label}
              onClick={() => onStepsChange(q.steps)}
              className={`rounded-lg border p-2.5 text-center transition-colors ${
                activeQuality.label === q.label
                  ? 'border-pink-500 bg-pink-50 dark:bg-pink-900/20 ring-1 ring-pink-500/30'
                  : 'border-gray-200 dark:border-gray-700 hover:border-gray-300 dark:hover:border-gray-600'
              }`}
            >
              <div className={`text-xs font-medium ${activeQuality.label === q.label ? 'text-pink-700 dark:text-pink-300' : 'text-gray-700 dark:text-gray-300'}`}>
                {q.label}
              </div>
              <div className="text-[10px] text-gray-400 dark:text-gray-500 mt-0.5">{q.desc}</div>
              <div className="text-[9px] text-gray-300 dark:text-gray-600 mt-0.5">{q.est} · {q.steps} steps</div>
            </button>
          ))}
        </div>
      </div>

      {/* Guidance + Num Images row */}
      <div className="grid grid-cols-2 gap-4">
        <div className="space-y-1">
          <div className="flex justify-between">
            <label className="text-xs text-gray-500 dark:text-gray-400">Prompt Adherence</label>
            <span className="text-xs text-gray-400 dark:text-gray-500">{guidanceScale.toFixed(1)}</span>
          </div>
          <input
            type="range"
            min="1"
            max="10"
            step="0.5"
            value={guidanceScale}
            onChange={(e) => onGuidanceChange(parseFloat(e.target.value))}
            className="w-full accent-pink-500"
          />
          <div className="flex justify-between text-[9px] text-gray-400 dark:text-gray-500">
            <span>Creative</span>
            <span>Faithful</span>
          </div>
        </div>
        <div className="space-y-1">
          <label className="text-xs text-gray-500 dark:text-gray-400">Images</label>
          <select
            value={numImages}
            onChange={(e) => onNumImagesChange(parseInt(e.target.value))}
            className="w-full rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-2 py-1 text-xs text-gray-900 dark:text-gray-300 focus:border-pink-500 focus:outline-none"
          >
            {[1, 2, 3, 4].map((n) => (
              <option key={n} value={n}>{n} image{n > 1 ? 's' : ''}</option>
            ))}
          </select>
        </div>
      </div>

      {/* Navigation */}
      <div className="flex justify-between pt-2">
        <button
          onClick={onBack}
          className="rounded-lg border border-gray-200 dark:border-gray-700 px-4 py-2 text-sm text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors"
        >
          ← Back
        </button>
        <button
          onClick={onNext}
          className="rounded-lg bg-pink-600 px-5 py-2 text-sm font-medium text-white hover:bg-pink-500 transition-colors"
        >
          Next: Review →
        </button>
      </div>
    </div>
  );
}
