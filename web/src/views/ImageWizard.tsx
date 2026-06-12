import { useState, useEffect } from 'react';
import type { ImageConfig, ImagePreset, LoRAModel } from '../types';
import { api } from '../api';
import { ImageWizardToolbar } from '../components/ImageWizardToolbar';
import { ImageGallery } from '../components/ImageGallery';
import { StepDescribe } from '../components/wizard/StepDescribe';
import { StepStyle } from '../components/wizard/StepStyle';
import { StepCompose } from '../components/wizard/StepCompose';
import { StepReview } from '../components/wizard/StepReview';
import { useToast } from '../components/Toast';

type Step = 1 | 2 | 3 | 4;

const STEP_LABELS = ['Describe', 'Style', 'Compose', 'Generate'];

const DEFAULT_CONFIG: ImageConfig = {
  prompt: '',
  negative_prompt: '',
  width: 1024,
  height: 1024,
  num_inference_steps: 8,
  guidance_scale: 3.5,
  seed: null,
  num_images: 1,
  lora_name: '',
  lora_strength: 1.0,
  output_format: 'png',
  scheduler: '',
};

interface Props {
  imageModelRunning: boolean;
  imageModelId: string;
  imageModelName: string;
  onStart: (id: string) => void;
  onAdvancedMode: (config: ImageConfig) => void;
  applyTemplate?: { category: string; config: Record<string, unknown> } | null;
  onTemplateApplied?: () => void;
}

export function ImageWizard({ imageModelRunning, imageModelId, imageModelName, onStart, onAdvancedMode, applyTemplate, onTemplateApplied }: Props) {
  const [step, setStep] = useState<Step>(1);
  const [config, setConfig] = useState<ImageConfig>({ ...DEFAULT_CONFIG });
  const [loras, setLoras] = useState<LoRAModel[]>([]);
  const [showGallery, setShowGallery] = useState(false);
  const { addToast } = useToast();

  useEffect(() => {
    api.listImageLoras().then(setLoras).catch(() => {});
  }, []);

  // Apply template
  useEffect(() => {
    if (applyTemplate?.category === 'image' && applyTemplate.config) {
      const cfg = applyTemplate.config as unknown as ImageConfig;
      setConfig({ ...DEFAULT_CONFIG, ...cfg });
      onTemplateApplied?.();
    }
  }, [applyTemplate]);

  // Load preset
  function handleLoadPreset(preset: ImagePreset) {
    setConfig({ ...DEFAULT_CONFIG, ...preset.config });
    setStep(4); // Jump to review
  }

  // Step handlers
  function handleGenerate(passedConfig: ImageConfig): Promise<{ id: string } | null> {
    return (async () => {
      try {
        const result = await api.generateImage(passedConfig);
        if (result.auto_started) addToast(`Auto-started ${result.auto_started}`, 'info');
        return { id: result.id };
      } catch (e: any) {
        addToast(e?.detail || 'Generation failed', 'error');
        return null;
      }
    })();
  }

  async function handleSchedule(passedConfig: ImageConfig, scheduledFor: string) {
    try {
      const result = await api.scheduleImageGeneration(passedConfig, scheduledFor);
      addToast(`Scheduled for ${new Date(result.scheduled_for).toLocaleString()}`, 'success');
    } catch (e: any) {
      addToast(e?.detail || 'Failed to schedule', 'error');
    }
  }

  if (!imageModelRunning) {
    return (
      <div className="flex flex-col items-center justify-center gap-6 py-20">
        <div className="text-6xl">🎨</div>
        <h2 className="text-xl font-semibold">Image Generation</h2>
        <p className="max-w-md text-center text-sm text-gray-400">
          Generate images with guided style and composition controls. Start an image model to begin.
        </p>
        <button
          onClick={() => imageModelId ? onStart(imageModelId) : undefined}
          className="rounded-lg bg-pink-600 px-6 py-2.5 text-sm font-medium text-white transition-colors hover:bg-pink-500"
        >
          Start Image Model
        </button>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      {/* Toolbar */}
      <ImageWizardToolbar
        imageModelRunning={imageModelRunning}
        imageModelName={imageModelName}
        onStartModel={() => imageModelId && onStart(imageModelId)}
        onAdvancedMode={onAdvancedMode}
        onLoadPreset={handleLoadPreset}
        onToggleGallery={() => setShowGallery(!showGallery)}
        showGallery={showGallery}
        currentConfig={config}
      />

      {showGallery ? (
        <div className="flex-1 overflow-hidden">
          <ImageGallery />
        </div>
      ) : (
        <>
          {/* Step indicator */}
          <div className="flex items-center border-b border-gray-200 dark:border-gray-800 px-4 py-2">
            {STEP_LABELS.map((label, i) => {
              const stepNum = (i + 1) as Step;
              const isActive = step === stepNum;
              const isCompleted = step > stepNum;
              return (
                <button
                  key={label}
                  onClick={() => setStep(stepNum)}
                  className={`flex items-center gap-1.5 px-3 py-1 text-xs transition-colors ${
                    isActive
                      ? 'text-pink-700 dark:text-pink-300 font-medium'
                      : isCompleted
                        ? 'text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200'
                        : 'text-gray-300 dark:text-gray-600'
                  }`}
                >
                  <span className={`inline-flex items-center justify-center h-5 w-5 rounded-full text-[10px] font-medium ${
                    isActive
                      ? 'bg-pink-600 text-white'
                      : isCompleted
                        ? 'bg-gray-200 dark:bg-gray-700 text-gray-600 dark:text-gray-300'
                        : 'bg-gray-100 dark:bg-gray-800 text-gray-400 dark:text-gray-600'
                  }`}>
                    {isCompleted ? '✓' : stepNum}
                  </span>
                  <span className="hidden sm:inline">{label}</span>
                </button>
              );
            })}
          </div>

          {/* Step content */}
          <div className="flex-1 overflow-y-auto p-6">
            {step === 1 && (
              <StepDescribe
                prompt={config.prompt}
                negativePrompt={config.negative_prompt}
                onPromptChange={(prompt) => setConfig({ ...config, prompt })}
                onNegativePromptChange={(negative_prompt) => setConfig({ ...config, negative_prompt })}
                onNext={() => setStep(2)}
              />
            )}
            {step === 2 && (
              <StepStyle
                loras={loras}
                selectedLora={config.lora_name}
                loraStrength={config.lora_strength}
                onSelect={(name, strength) => setConfig({ ...config, lora_name: name, lora_strength: strength })}
                onBack={() => setStep(1)}
                onNext={() => setStep(3)}
              />
            )}
            {step === 3 && (
              <StepCompose
                width={config.width}
                height={config.height}
                qualitySteps={config.num_inference_steps}
                guidanceScale={config.guidance_scale}
                numImages={config.num_images}
                onDimensionsChange={(w, h) => setConfig({ ...config, width: w, height: h })}
                onStepsChange={(s) => setConfig({ ...config, num_inference_steps: s })}
                onGuidanceChange={(g) => setConfig({ ...config, guidance_scale: g })}
                onNumImagesChange={(n) => setConfig({ ...config, num_images: n })}
                onBack={() => setStep(2)}
                onNext={() => setStep(4)}
              />
            )}
            {step === 4 && (
              <StepReview
                config={config}
                onGenerate={handleGenerate}
                onSchedule={handleSchedule}
                onJumpToStep={(s) => setStep(s as Step)}
              />
            )}
          </div>
        </>
      )}
    </div>
  );
}
