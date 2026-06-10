const BASE = 'http://localhost:8080';

export function HelpVoice({ onBack }: { onBack: () => void }) {
  return (
    <div className="mx-auto max-w-4xl space-y-10">
      <BackHeader onBack={onBack} title="Voice Services" sub="Whisper STT + F5-TTS" />
      <Intro />
      <Prerequisites />
      <QuickStart />
      <SttSection />
      <TtsSection />
      <PresetsSection />
      <BatchSection />
      <DialogueSection />
      <StreamingSection />
      <ConversationPipeline />
      <ExternalSection />
      <SupportedEndpoints />
    </div>
  );
}

function BackHeader({ onBack, title, sub }: { onBack: () => void; title: string; sub: string }) {
  return (
    <div className="flex items-center gap-4">
      <button onClick={onBack} className="text-sm text-gray-400 hover:text-white transition-colors">
        &larr; Back
      </button>
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
        <p className="text-xs text-amber-400/70 font-medium uppercase tracking-widest">{sub}</p>
      </div>
    </div>
  );
}

function SectionTitle({ children }: { children: React.ReactNode }) {
  return <h2 className="text-lg font-semibold border-b border-gray-800 pb-2">{children}</h2>;
}

function Code({ children }: { children: string }) {
  return (
    <pre className="overflow-x-auto rounded-lg bg-gray-950 border border-gray-800 p-4 text-xs leading-relaxed text-gray-300">
      <code>{children}</code>
    </pre>
  );
}

function Badge({ method }: { method: string }) {
  const colors: Record<string, string> = {
    GET: 'bg-emerald-500/20 text-emerald-400',
    POST: 'bg-blue-500/20 text-blue-400',
    PATCH: 'bg-amber-500/20 text-amber-400',
    DELETE: 'bg-red-500/20 text-red-400',
    WS: 'bg-cyan-500/20 text-cyan-400',
  };
  return (
    <span className={`inline-block rounded px-1.5 py-0.5 text-[10px] font-bold ${colors[method] || 'bg-gray-700 text-gray-300'}`}>
      {method}
    </span>
  );
}

function Endpoint({ method, path, desc }: { method: string; path: string; desc: string }) {
  return (
    <div className="flex items-start gap-3 py-2">
      <Badge method={method} />
      <code className="text-sm text-gray-200 shrink-0">{path}</code>
      <span className="text-sm text-gray-500">{desc}</span>
    </div>
  );
}

function Intro() {
  return (
    <div className="space-y-3 text-sm text-gray-400 leading-relaxed">
      <p>
        Stack provides two voice services: <strong className="text-gray-200">Whisper STT</strong> for speech-to-text and{' '}
        <strong className="text-gray-200">F5-TTS</strong> for text-to-speech with voice cloning. Both are managed as builtin services
        with automatic memory budgeting through the Stack arbiter.
      </p>
      <div className="grid grid-cols-2 gap-3">
        <div className="rounded-lg border border-gray-800 bg-gray-900 p-3">
          <div className="text-xs text-gray-500 uppercase tracking-wide">Whisper STT (large-v3)</div>
          <div className="mt-1 text-gray-300 font-medium">~3 GB VRAM</div>
          <div className="text-xs text-gray-500">CPU with int8 quantization. Fast enough for real-time.</div>
        </div>
        <div className="rounded-lg border border-gray-800 bg-gray-900 p-3">
          <div className="text-xs text-gray-500 uppercase tracking-wide">F5-TTS (Voice Cloning)</div>
          <div className="mt-1 text-gray-300 font-medium">~6 GB VRAM</div>
          <div className="text-xs text-gray-500">Zero-shot voice cloning from a short reference clip.</div>
        </div>
      </div>
    </div>
  );
}

function Prerequisites() {
  return (
    <>
      <SectionTitle>Prerequisites</SectionTitle>
      <ol className="list-decimal list-inside space-y-2 text-sm text-gray-400">
        <li>
          Start the services via the API or UI:{' '}
          <code className="text-blue-400">POST /api/v1/models/whisper-stt/start</code> and{' '}
          <code className="text-blue-400">POST /api/v1/models/f5-tts/start</code>
        </li>
        <li>Wait for both to reach <code className="text-emerald-400">running</code> status</li>
        <li>Total VRAM required: <strong className="text-gray-200">~9 GB</strong></li>
      </ol>
      <Code>{`# Start both services
curl -X POST ${BASE}/api/v1/models/whisper-stt/start
curl -X POST ${BASE}/api/v1/models/f5-tts/start

# Check status
curl ${BASE}/api/v1/system/status`}</Code>
    </>
  );
}

function QuickStart() {
  return (
    <>
      <SectionTitle>Quick Start</SectionTitle>
      <p className="text-sm text-gray-400">
        The fastest path from text to speech and back again.
      </p>
      <Code>{`# 1. Synthesize speech (uses default voice)
curl -X POST ${BASE}/voice/synthesize \\
  -F "text=Hello, this is a test of the voice system." \\
  -o output.wav

# 2. Transcribe it back
curl -X POST ${BASE}/voice/transcribe \\
  -F "file=@output.wav" \\
  -F "language=en"

# 3. Synthesize with a preset voice
curl -X POST ${BASE}/voice/synthesize \\
  -F "text=Speaking with a cloned voice now." \\
  -F "preset_id=<your-preset-id>" \\
  -o cloned.wav`}</Code>
    </>
  );
}

function SttSection() {
  return (
    <>
      <SectionTitle>Speech-to-Text (Whisper)</SectionTitle>
      <Endpoint method="POST" path="/voice/transcribe" desc="Transcribe audio to text" />
      <p className="text-sm text-gray-400 mt-2">Request body is <code>multipart/form-data</code>:</p>
      <table className="w-full text-sm mt-2">
        <thead>
          <tr className="text-left text-xs text-gray-500 uppercase">
            <th className="pb-2">Field</th><th className="pb-2">Type</th><th className="pb-2">Required</th><th className="pb-2">Description</th>
          </tr>
        </thead>
        <tbody className="text-gray-400">
          <tr><td className="py-1 text-gray-200">file</td><td>file</td><td>yes</td><td>Audio file (wav, mp3, webm, flac, ogg)</td></tr>
          <tr><td className="py-1 text-gray-200">language</td><td>string</td><td>no</td><td>Language hint, e.g. "en", "es", "fr"</td></tr>
        </tbody>
      </table>
      <Code>{`curl -X POST ${BASE}/voice/transcribe \\
  -F "file=@recording.mp3" \\
  -F "language=en"

# Response:
# { "text": "Hello world", "language": "en", "duration": 3.2 }`}</Code>
    </>
  );
}

function TtsSection() {
  return (
    <>
      <SectionTitle>Text-to-Speech (F5-TTS)</SectionTitle>
      <Endpoint method="POST" path="/voice/synthesize" desc="Synthesize speech with optional voice cloning" />
      <p className="text-sm text-gray-400 mt-2">
        Request body is <code>multipart/form-data</code>. Either <code>preset_id</code> or <code>ref_audio</code> provides the reference voice.
        If neither is given, a default voice is used.
      </p>
      <table className="w-full text-sm mt-2">
        <thead>
          <tr className="text-left text-xs text-gray-500 uppercase">
            <th className="pb-2">Field</th><th className="pb-2">Type</th><th className="pb-2">Default</th><th className="pb-2">Description</th>
          </tr>
        </thead>
        <tbody className="text-gray-400">
          <tr><td className="py-1 text-gray-200">text</td><td>string</td><td className="text-red-400">required</td><td>Text to synthesize</td></tr>
          <tr><td className="py-1 text-gray-200">preset_id</td><td>string</td><td>""</td><td>Voice preset ID (resolves ref audio)</td></tr>
          <tr><td className="py-1 text-gray-200">ref_audio</td><td>file</td><td>&mdash;</td><td>Custom reference audio for cloning</td></tr>
          <tr><td className="py-1 text-gray-200">ref_text</td><td>string</td><td>""</td><td>Reference text matching the voice sample</td></tr>
          <tr><td className="py-1 text-gray-200">speed</td><td>float</td><td>1.0</td><td>Speech speed (0.5 - 2.0)</td></tr>
          <tr><td className="py-1 text-gray-200">cfg_strength</td><td>float</td><td>2.0</td><td>Voice matching strength (0.5 - 5.0). Higher = closer match.</td></tr>
          <tr><td className="py-1 text-gray-200">nfe_step</td><td>int</td><td>32</td><td>Quality steps (8-64). Higher = better but slower.</td></tr>
          <tr><td className="py-1 text-gray-200">sway_sampling_coef</td><td>float</td><td>-1.0</td><td>Variation: -1.0 consistent, 1.0 random</td></tr>
          <tr><td className="py-1 text-gray-200">remove_silence</td><td>bool</td><td>false</td><td>Strip silence from output</td></tr>
          <tr><td className="py-1 text-gray-200">seed</td><td>string</td><td>""</td><td>Random seed for reproducibility</td></tr>
          <tr><td className="py-1 text-gray-200">cross_fade_duration</td><td>float</td><td>0.15</td><td>Cross-fade between chunks (seconds)</td></tr>
        </tbody>
      </table>
      <p className="text-xs text-gray-500 mt-2">
        Response is <code className="text-gray-400">audio/wav</code> binary. The header <code className="text-gray-400">X-Generation-Id</code> contains the history ID.
      </p>
      <Code>{`# Basic synthesis
curl -X POST ${BASE}/voice/synthesize \\
  -F "text=The quick brown fox jumps over the lazy dog." \\
  -o basic.wav

# Voice cloning from a reference clip
curl -X POST ${BASE}/voice/synthesize \\
  -F "text=This sounds like the reference speaker." \\
  -F "ref_audio=@voice_sample.wav" \\
  -F "ref_text=This is what the reference speaker sounds like." \\
  -F "cfg_strength=2.5" \\
  -F "speed=0.95" \\
  -o cloned.wav

# Using a saved preset
curl -X POST ${BASE}/voice/synthesize \\
  -F "text=Speaking with a saved voice." \\
  -F "preset_id=abc123" \\
  -o preset.wav`}</Code>

      <h3 className="text-sm font-semibold mt-6 mb-2 text-gray-300">Markup Synthesis</h3>
      <Endpoint method="POST" path="/voice/synthesize/markup" desc="Synthesize with SSML-like control tags" />
      <p className="text-sm text-gray-400">
        Supports tags: <code className="text-gray-300">[slow]...[/slow]</code>, <code className="text-gray-300">[fast]...[/fast]</code>,{' '}
        <code className="text-gray-300">[whisper]...[/whisper]</code>, <code className="text-gray-300">[break]</code>,{' '}
        <code className="text-gray-300">[pause:2s]</code>.
      </p>
      <Code>{`curl -X POST ${BASE}/voice/synthesize/markup \\
  -H "Content-Type: application/json" \\
  -d '{
    "text": "Normal speed. [slow]Now slower.[/slow] [pause:1s] And a whisper: [whisper]secret[/whisper].",
    "preset_id": "abc123",
    "nfe_step": 32
  }' \\
  -o markup.wav`}</Code>
    </>
  );
}

function PresetsSection() {
  return (
    <>
      <SectionTitle>Voice Presets</SectionTitle>
      <p className="text-sm text-gray-400">
        Presets store a reference audio clip and its text so you can reuse a voice without re-uploading.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="GET" path="/voice/presets" desc="List presets. Filters: ?q=search&emotion=warm&tag=spanish" />
        <Endpoint method="GET" path="/voice/presets/{id}/audio" desc="Get preset reference audio (WAV)" />
        <Endpoint method="POST" path="/voice/presets" desc="Create preset (multipart: name, audio, ref_text, gender, accent)" />
        <Endpoint method="PATCH" path="/voice/presets/{id}" desc="Update preset fields or audio" />
        <Endpoint method="DELETE" path="/voice/presets/{id}" desc="Delete preset and its audio" />
      </div>
      <Code>{`# List all presets
curl ${BASE}/voice/presets

# Create a preset from a voice sample
curl -X POST ${BASE}/voice/presets \\
  -F "name=Narrator" \\
  -F "description=Deep, calm narration voice" \\
  -F "gender=male" \\
  -F "accent=american" \\
  -F "ref_text=The reference text that was spoken in the sample." \\
  -F "audio=@narrator_sample.wav"

# Response:
# { "status": "created", "preset": { "id": "abc123", "name": "Narrator", ... } }`}</Code>
    </>
  );
}

function BatchSection() {
  return (
    <>
      <SectionTitle>Batch Generation</SectionTitle>
      <p className="text-sm text-gray-400">
        Process many texts in one job. Poll for status, then download as ZIP.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="POST" path="/voice/batch" desc="Start batch job (JSON body)" />
        <Endpoint method="GET" path="/voice/batch/{job_id}" desc="Poll batch status" />
        <Endpoint method="GET" path="/voice/batch/{job_id}/download" desc="Download completed batch as ZIP" />
      </div>
      <Code>{`# Submit a batch
curl -X POST ${BASE}/voice/batch \\
  -H "Content-Type: application/json" \\
  -d '{
    "texts": ["First line.", "Second line.", "Third line."],
    "preset_id": "abc123",
    "speed": 1.0,
    "nfe_step": 32
  }'
# Response: { "job_id": "xyz789", "total": 3 }

# Poll status
curl ${BASE}/voice/batch/xyz789
# Response: { "id": "xyz789", "status": "processing", "total": 3, "completed": 1, "error": null }

# Download when done
curl ${BASE}/voice/batch/xyz789/download -o batch.zip`}</Code>
    </>
  );
}

function DialogueSection() {
  return (
    <>
      <SectionTitle>Dialogue Generation</SectionTitle>
      <p className="text-sm text-gray-400">
        Generate multi-speaker dialogue with different voice presets per speaker.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="POST" path="/voice/dialogue/preview" desc="Parse script and return speakers/lines" />
        <Endpoint method="POST" path="/voice/dialogue" desc="Synthesize full dialogue to WAV" />
      </div>
      <Code>{`# Preview a script (no generation)
curl -X POST ${BASE}/voice/dialogue/preview \\
  -H "Content-Type: application/json" \\
  -d '{ "script": "Alice: Hello!\\nBob: Hey there, how are you?" }'
# Response: { "speakers": ["Alice", "Bob"], "line_count": 2, "lines": [...] }

# Generate dialogue audio
curl -X POST ${BASE}/voice/dialogue \\
  -H "Content-Type: application/json" \\
  -d '{
    "script": "Alice: Welcome to the show.\\nBob: Thanks for having me!",
    "speaker_presets": { "Alice": "preset-alice", "Bob": "preset-bob" },
    "nfe_step": 32
  }' \\
  -o dialogue.wav`}</Code>
    </>
  );
}

function StreamingSection() {
  return (
    <>
      <SectionTitle>Streaming &amp; WebSocket</SectionTitle>
      <p className="text-sm text-gray-400">
        For real-time playback, use streaming TTS or the WebSocket endpoint.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="POST" path="/voice/synthesize/stream" desc="Stream audio chunks (same params as /synthesize)" />
        <Endpoint method="WS" path="/ws/tts" desc="WebSocket TTS — send JSON, receive binary audio chunks" />
      </div>
      <Code>{`# WebSocket TTS protocol:
# 1. Connect:  ws://localhost:8080/ws/tts
# 2. Send JSON:
{
  "text": "Hello world",
  "preset_id": "abc123",
  "speed": 1.0,
  "cfg_strength": 2.0,
  "nfe_step": 32,
  "sway_sampling_coef": -1.0,
  "remove_silence": false,
  "seed": ""
}
# 3. Receive: binary WAV chunks
# 4. Final message: { "type": "done", "duration": 2.5, "bytes": 220500 }`}</Code>
    </>
  );
}

function ConversationPipeline() {
  return (
    <>
      <SectionTitle>Voice Conversation Pipeline</SectionTitle>
      <p className="text-sm text-gray-400">
        Full voice-to-voice pipeline: <strong className="text-gray-200">STT → LLM → TTS</strong>. Send audio, get back a transcription, LLM response, and synthesized reply audio.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="POST" path="/voice/conversation" desc="Voice-to-voice: audio in → audio + text out" />
      </div>
      <p className="text-sm text-gray-400 mt-2">Request body is <code>multipart/form-data</code>:</p>
      <table className="w-full text-sm mt-2">
        <thead>
          <tr className="text-left text-xs text-gray-500 uppercase">
            <th className="pb-2">Field</th><th className="pb-2">Type</th><th className="pb-2">Required</th><th className="pb-2">Description</th>
          </tr>
        </thead>
        <tbody className="text-gray-400">
          <tr><td className="py-1 text-gray-200">audio</td><td>file</td><td>yes</td><td>User speech audio</td></tr>
          <tr><td className="py-1 text-gray-200">voice</td><td>file</td><td>no</td><td>Reference voice for TTS response</td></tr>
          <tr><td className="py-1 text-gray-200">system_prompt</td><td>string</td><td>no</td><td>LLM system prompt</td></tr>
          <tr><td className="py-1 text-gray-200">history</td><td>string</td><td>no</td><td>JSON conversation history</td></tr>
          <tr><td className="py-1 text-gray-200">language</td><td>string</td><td>no</td><td>Language hint (default: "en")</td></tr>
        </tbody>
      </table>
      <Code>{`curl -X POST ${BASE}/api/v1/voice/conversation \\
  -F "audio=@my_question.wav" \\
  -F "language=en" \\
  -F "voice=@reference_voice.wav"
# Response:
# {
#   "transcription": "What is quantum computing?",
#   "response": "Quantum computing uses quantum mechanics...",
#   "audio": "<base64-encoded WAV>"
# }`}</Code>
      <div className="rounded-lg border border-amber-500/20 bg-amber-500/5 p-3 mt-3 text-xs text-amber-300">
        <strong>Tip:</strong> Requires both Whisper STT and an LLM to be running. The voice reference file is optional — without it, the default TTS voice is used.
      </div>
    </>
  );
}

function ExternalSection() {
  return (
    <>
      <SectionTitle>External API (for AI agents)</SectionTitle>
      <p className="text-sm text-gray-400">
        The external endpoints accept JSON bodies and require Bearer token auth. Designed for programmatic access by AI agents and integrations.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="GET" path="/api/v1/voice/external/health" desc="Check STT/TTS availability" />
        <Endpoint method="GET" path="/api/v1/voice/external/presets" desc="List presets" />
        <Endpoint method="POST" path="/api/v1/voice/external/synthesize" desc="JSON-based TTS (no multipart)" />
        <Endpoint method="POST" path="/api/v1/voice/external/transcribe" desc="Transcribe raw audio bytes" />
      </div>
      <Code>{`# Check service health
curl ${BASE}/api/v1/voice/external/health
# Response: { "stt": "running", "tts": "running" }

# Synthesize (JSON body, no file upload needed)
curl -X POST ${BASE}/api/v1/voice/external/synthesize \\
  -H "Authorization: Bearer stack-dev-key-change-me" \\
  -H "Content-Type: application/json" \\
  -d '{
    "text": "Hello from the external API.",
    "preset_id": "abc123",
    "speed": 1.0,
    "cfg_strength": 2.0,
    "nfe_step": 32
  }' \\
  -o external.wav

# Transcribe audio bytes
curl -X POST ${BASE}/api/v1/voice/external/transcribe \\
  -H "Authorization: Bearer stack-dev-key-change-me" \\
  -H "Content-Type: audio/wav" \\
  --data-binary @recording.wav`}</Code>
    </>
  );
}

function SupportedEndpoints() {
  const endpoints = [
    { method: 'GET', path: '/voice/presets', desc: 'List presets (filters: q, emotion, tag)' },
    { method: 'GET', path: '/voice/presets/{id}/audio', desc: 'Get reference audio' },
    { method: 'POST', path: '/voice/presets', desc: 'Create preset' },
    { method: 'PATCH', path: '/voice/presets/{id}', desc: 'Update preset' },
    { method: 'DELETE', path: '/voice/presets/{id}', desc: 'Delete preset' },
    { method: 'GET', path: '/voice/history', desc: 'List generation history (filter: starred)' },
    { method: 'GET', path: '/voice/history/{id}/audio', desc: 'Get generation audio' },
    { method: 'PATCH', path: '/voice/history/{id}', desc: 'Star/tag a generation' },
    { method: 'DELETE', path: '/voice/history/{id}', desc: 'Delete generation' },
    { method: 'POST', path: '/voice/history/{id}/regenerate', desc: 'Re-generate from saved params' },
    { method: 'GET', path: '/voice/pronunciations', desc: 'List pronunciation rules' },
    { method: 'POST', path: '/voice/pronunciations', desc: 'Add pronunciation rule (word + replacement)' },
    { method: 'PATCH', path: '/voice/pronunciations/{id}', desc: 'Update pronunciation' },
    { method: 'DELETE', path: '/voice/pronunciations/{id}', desc: 'Delete pronunciation' },
    { method: 'POST', path: '/voice/compare/{preset_id}', desc: 'A/B comparison synthesis' },
    { method: 'GET', path: '/voice/ambient', desc: 'List ambient background tracks' },
    { method: 'POST', path: '/voice/ambient', desc: 'Upload ambient track' },
    { method: 'DELETE', path: '/voice/ambient/{id}', desc: 'Delete ambient track' },
    { method: 'POST', path: '/voice/mix', desc: 'Mix voice with ambient (ducking support)' },
  ];
  return (
    <>
      <SectionTitle>Full Endpoint Reference</SectionTitle>
      <div className="divide-y divide-gray-800/50">
        {endpoints.map((ep, i) => (
          <Endpoint key={i} {...ep} />
        ))}
      </div>
    </>
  );
}
