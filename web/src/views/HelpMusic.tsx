const BASE = 'https://spark01.badger-eel.ts.net';

export function HelpMusic({ onBack }: { onBack: () => void }) {
  return (
    <div className="mx-auto max-w-4xl space-y-10">
      <BackHeader onBack={onBack} title="Music Generation" sub="ACE-Step 1.5" />
      <Intro />
      <StackApi />
      <Generation />
      <ChatAssistant />
      <PresetsHistorySamples />
      <Loras />
      <ExternalApi />
      <BatchGeneration />
      <AudioFormats />
      <GradioApi />
      <FullWorkflow />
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
        <p className="text-xs text-violet-400/70 font-medium uppercase tracking-widest">{sub}</p>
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
        Music generation is powered by <strong className="text-gray-200">ACE-Step 1.5</strong>, a diffusion-based music synthesis model.
        It supports text-to-music generation, cover generation, track separation, vocal-to-BGM extraction, and more.
      </p>
      <div className="rounded-lg border border-gray-800 bg-gray-900 p-3">
        <div className="text-xs text-gray-500 uppercase tracking-wide">ACE-Step 1.5</div>
        <div className="mt-1 text-gray-300 font-medium">~13 GB VRAM (with LM)</div>
        <div className="text-xs text-gray-500">Uses PyTorch LM backend. Auto-starts when you hit the generate endpoint.</div>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div className="rounded-lg border border-gray-800 bg-gray-900 p-3">
          <div className="text-xs text-gray-500 uppercase tracking-wide">Stack API</div>
          <div className="mt-1 text-gray-300 font-medium">REST endpoints for generation</div>
          <div className="text-xs text-gray-500">/api/v1/music/* — auto-start, status, audio</div>
        </div>
        <div className="rounded-lg border border-gray-800 bg-gray-900 p-3">
          <div className="text-xs text-gray-500 uppercase tracking-wide">Gradio UI</div>
          <div className="mt-1 text-gray-300 font-medium">Interactive generation interface</div>
          <div className="text-xs text-gray-500">Port 7860 — embedded in the Music view</div>
        </div>
      </div>
    </div>
  );
}

function StackApi() {
  return (
    <>
      <SectionTitle>Stack Music API</SectionTitle>
      <p className="text-sm text-gray-400">
        The primary way to generate music programmatically. Stack wraps ACE-Step with a REST API
        that handles service lifecycle, status tracking, and file management.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="POST" path="/api/v1/music/generate" desc="Start generation (auto-starts ACE-Step)" />
        <Endpoint method="GET" path="/api/v1/music/generate/{id}" desc="Poll generation status" />
        <Endpoint method="GET" path="/api/v1/music/generate/{id}/audio" desc="Get generated audio (MP3)" />
      </div>
    </>
  );
}

function Generation() {
  return (
    <>
      <SectionTitle>Generation</SectionTitle>
      <p className="text-sm text-gray-400">
        Submit a generation request with a rich config object. The service auto-starts if not running.
        Poll the status endpoint until complete, then fetch the audio.
      </p>
      <table className="w-full text-sm mt-3">
        <thead>
          <tr className="text-left text-xs text-gray-500 uppercase">
            <th className="pb-2">Field</th><th className="pb-2">Type</th><th className="pb-2">Default</th><th className="pb-2">Description</th>
          </tr>
        </thead>
        <tbody className="text-gray-400">
          <tr><td className="py-1 text-gray-200">config.caption</td><td>string</td><td>""</td><td>Rich description of desired sound <strong className="text-amber-400">(most important)</strong></td></tr>
          <tr><td className="py-1 text-gray-200">config.lyrics</td><td>string</td><td>""</td><td>Lyrics with tags: [Verse], [Chorus], [Bridge], [Intro], [Outro]</td></tr>
          <tr><td className="py-1 text-gray-200">config.genre</td><td>string</td><td>""</td><td>Genre: Pop, Rock, Jazz, Electronic, etc.</td></tr>
          <tr><td className="py-1 text-gray-200">config.sub_style</td><td>string</td><td>""</td><td>Artist/style reference</td></tr>
          <tr><td className="py-1 text-gray-200">config.tempo</td><td>string</td><td>"120"</td><td>BPM (60–200)</td></tr>
          <tr><td className="py-1 text-gray-200">config.mood</td><td>string</td><td>""</td><td>Mood: Upbeat, Melancholic, Energetic, etc.</td></tr>
          <tr><td className="py-1 text-gray-200">config.duration</td><td>int</td><td>180</td><td>Duration in seconds (10–600)</td></tr>
          <tr><td className="py-1 text-gray-200">config.language</td><td>string</td><td>"English"</td><td>Vocal language</td></tr>
          <tr><td className="py-1 text-gray-200">config.instrumental</td><td>bool</td><td>false</td><td>No vocals</td></tr>
          <tr><td className="py-1 text-gray-200">config.vocal_description</td><td>string</td><td>""</td><td>Singer: gender, tone, style</td></tr>
          <tr><td className="py-1 text-gray-200">config.key</td><td>string</td><td>""</td><td>Musical key: "C major", "A minor"</td></tr>
          <tr><td className="py-1 text-gray-200">config.lora_name</td><td>string</td><td>""</td><td>LoRA style model name</td></tr>
          <tr><td className="py-1 text-gray-200">config.lora_strength</td><td>float</td><td>1.0</td><td>LoRA strength (0.0–1.0)</td></tr>
          <tr><td className="py-1 text-gray-200">config.negative_prompt</td><td>string</td><td>""</td><td>What to avoid</td></tr>
          <tr><td className="py-1 text-gray-200">config.output_format</td><td>string</td><td>"mp3"</td><td>Audio format: wav, mp3, ogg, flac</td></tr>
          <tr><td className="py-1 text-gray-200">config.scheduled_for</td><td>ISO datetime</td><td>null</td><td>Schedule generation for later (e.g., "2026-06-10T14:30:00Z")</td></tr>
        </tbody>
      </table>
      <Code>{`# Generate a song
curl -X POST ${BASE}/api/v1/music/generate \\
  -H "Content-Type: application/json" \\
  -d '{
    "config": {
      "title": "Summer Vibes",
      "caption": "Upbeat electronic dance with heavy bass and euphoric synths",
      "lyrics": "[Intro]\\n[Verse 1]\\nDancing in the sunlight\\n[Chorus]\\nSummer forever\\n[Outro]",
      "genre": "Electronic",
      "tempo": "128",
      "mood": "Upbeat",
      "duration": 180,
      "output_format": "wav"
    }
  }'
# Response: {"status": "started", "id": "gen_abc123"}

# Poll until completed (includes queue position if busy)
curl ${BASE}/api/v1/music/generate/gen_abc123
# {"id": "gen_abc123", "status": "queued", "queue_position": 2, "queue_eta_seconds": 180}
# {"id": "gen_abc123", "status": "generating", ...}
# {"id": "gen_abc123", "status": "completed", "audio_path": "...", "waveform_path": "...", "generation_time_seconds": 45}

# Get the audio
curl ${BASE}/api/v1/music/generate/gen_abc123/audio -o song.wav

# Get waveform preview
curl ${BASE}/api/v1/music/generate/gen_abc123/waveform -o waveform.png`}</Code>
      <h3 className="text-sm font-semibold mt-6 mb-2 text-gray-300">Scheduled Generation</h3>
      <p className="text-sm text-gray-400 mb-2">
        Schedule generation for a specific time. Useful for batch jobs or off-peak processing.
      </p>
      <Code>{`# Schedule generation for later
curl -X POST ${BASE}/api/v1/music/generate \\
  -H "Content-Type: application/json" \\
  -d '{
    "config": {
      "caption": "Morning meditation ambient",
      "genre": "Ambient",
      "scheduled_for": "2026-06-10T06:00:00Z"
    }
  }'
# Response: {"status": "scheduled", "id": "gen_xyz", "scheduled_for": "2026-06-10T06:00:00Z"}`}</Code>
    </>
  );
}

function ChatAssistant() {
  return (
    <>
      <SectionTitle>Music Chat Assistant</SectionTitle>
      <p className="text-sm text-gray-400">
        An LLM-powered assistant that helps design songs through conversation. It can search the web
        for lyrics and artist info, then output a structured config ready for generation.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="POST" path="/api/v1/music/chat" desc="Stream LLM chat with web search tools" />
      </div>
      <Code>{`curl -X POST ${BASE}/api/v1/music/chat \\
  -H "Content-Type: application/json" \\
  -d '{
    "messages": [
      {"role": "user", "content": "I want a chill lo-fi beat with vinyl crackle"}
    ]
  }'
# SSE stream with conversation.
# When ready, outputs a <<CONFIG>>...<<END>> JSON block
# containing all generation parameters.`}</Code>
      <div className="rounded-lg border border-gray-800 bg-gray-900 p-3 mt-3 text-xs text-gray-400">
        <strong className="text-gray-300">Tip:</strong> The chat endpoint returns SSE (Server-Sent Events). The assistant
        asks clarifying questions before outputting a config. It can use <code className="text-blue-400">web_search</code> and{' '}
        <code className="text-blue-400">web_scrape</code> tools to look up lyrics and artist details.
      </div>
    </>
  );
}

function PresetsHistorySamples() {
  return (
    <>
      <SectionTitle>Presets, History &amp; Samples</SectionTitle>
      <div className="space-y-1">
        <Endpoint method="GET" path="/api/v1/music/presets" desc="List saved music presets" />
        <Endpoint method="POST" path="/api/v1/music/presets" desc="Create preset" />
        <Endpoint method="PATCH" path="/api/v1/music/presets/{id}" desc="Update preset" />
        <Endpoint method="DELETE" path="/api/v1/music/presets/{id}" desc="Delete preset" />
      </div>
      <div className="space-y-1 mt-2">
        <Endpoint method="GET" path="/api/v1/music/history" desc="List generation history with filters" />
        <Endpoint method="PATCH" path="/api/v1/music/history/{id}" desc="Star/tag a generation" />
        <Endpoint method="DELETE" path="/api/v1/music/history/{id}" desc="Delete generation" />
      </div>
      <p className="text-sm text-gray-400 mt-2">
        History supports advanced filtering via query parameters:
      </p>
      <table className="w-full text-sm mt-2">
        <thead>
          <tr className="text-left text-xs text-gray-500 uppercase">
            <th className="pb-2">Parameter</th><th className="pb-2">Type</th><th className="pb-2">Description</th>
          </tr>
        </thead>
        <tbody className="text-gray-400">
          <tr><td className="py-1 text-gray-200">search</td><td>string</td><td>Search in title/caption/lyrics</td></tr>
          <tr><td className="py-1 text-gray-200">genre</td><td>string</td><td>Filter by genre</td></tr>
          <tr><td className="py-1 text-gray-200">starred</td><td>bool</td><td>Only starred items</td></tr>
          <tr><td className="py-1 text-gray-200">tags</td><td>string[]</td><td>Filter by tags (comma-separated)</td></tr>
          <tr><td className="py-1 text-gray-200">date_from</td><td>ISO date</td><td>Filter from date (e.g., 2026-01-01)</td></tr>
          <tr><td className="py-1 text-gray-200">date_to</td><td>ISO date</td><td>Filter until date</td></tr>
        </tbody>
      </table>
      <Code>{`# List history with filters
curl "${BASE}/api/v1/music/history?search=chill&genre=Lo-Fi&starred=true&date_from=2026-01-01"

# Filter by tags
curl "${BASE}/api/v1/music/history?tags=favorite,experiment"

# Paginate
curl "${BASE}/api/v1/music/history?limit=20&offset=40"`}</Code>
      <div className="space-y-1 mt-4">
        <Endpoint method="GET" path="/api/v1/music/samples" desc="List audio samples" />
        <Endpoint method="POST" path="/api/v1/music/samples" desc="Upload sample (multipart: name, audio)" />
        <Endpoint method="GET" path="/api/v1/music/samples/{id}/audio" desc="Get sample audio" />
        <Endpoint method="DELETE" path="/api/v1/music/samples/{id}" desc="Delete sample" />
      </div>
    </>
  );
}

function Loras() {
  return (
    <>
      <SectionTitle>LoRA Style Models</SectionTitle>
      <div className="space-y-1">
        <Endpoint method="GET" path="/api/v1/music/loras" desc="List available LoRA style adapters" />
      </div>
      <p className="text-sm text-gray-400 mt-2">
        Each LoRA has <code className="text-gray-300">name</code>, <code className="text-gray-300">display_name</code>,{' '}
        <code className="text-gray-300">trigger_words</code>, <code className="text-gray-300">strength</code>, and{' '}
        <code className="text-gray-300">description</code>. Use <code className="text-gray-300">lora_name</code> in the
        generation config to apply a style model.
      </p>
      <Code>{`# List available style models
curl ${BASE}/api/v1/music/loras
# [{name: "jazz_piano", display_name: "Jazz Piano", ...}, ...]

# Use one in generation
curl -X POST ${BASE}/api/v1/music/generate \\
  -H "Content-Type: application/json" \\
  -d '{"config": {"caption": "...", "lora_name": "jazz_piano", "lora_strength": 0.8}}'`}</Code>
    </>
  );
}

function ExternalApi() {
  return (
    <>
      <SectionTitle>External API (for AI Agents)</SectionTitle>
      <p className="text-sm text-gray-400">
        The external endpoints accept JSON bodies and require Bearer token auth. Designed for programmatic access by AI agents and integrations.
        All endpoints are prefixed with <code className="text-gray-300">/api/v1/music/external/</code>.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="GET" path="/api/v1/music/external/health" desc="Check music generation availability" />
        <Endpoint method="POST" path="/api/v1/music/external/generate" desc="JSON-based generation (no multipart)" />
        <Endpoint method="GET" path="/api/v1/music/external/generate/{id}" desc="Poll generation status" />
        <Endpoint method="GET" path="/api/v1/music/external/generate/{id}/audio" desc="Get generated audio" />
        <Endpoint method="POST" path="/api/v1/music/external/batch" desc="Batch generation request" />
        <Endpoint method="GET" path="/api/v1/music/external/history" desc="List history with filters" />
      </div>
      <Code>{`# Check service health
curl ${BASE}/api/v1/music/external/health \\
  -H "Authorization: Bearer YOUR_API_KEY"
# Response: { "status": "ok", "ace_step_running": true }

# Generate music (JSON body)
curl -X POST ${BASE}/api/v1/music/external/generate \\
  -H "Authorization: Bearer YOUR_API_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{
    "config": {
      "caption": "Upbeat electronic dance with heavy bass",
      "genre": "Electronic",
      "tempo": "128",
      "duration": 180,
      "output_format": "mp3"
    }
  }'
# Response: { "status": "started", "id": "gen_abc123" }

# Get audio with format specification
curl ${BASE}/api/v1/music/external/generate/gen_abc123/audio \\
  -H "Authorization: Bearer YOUR_API_KEY" \\
  -H "Accept: audio/wav" \\
  -o song.wav`}</Code>
      <div className="rounded-lg border border-cyan-500/20 bg-cyan-500/5 p-3 mt-3 text-xs text-cyan-300">
        <strong>Tip:</strong> The external API uses JSON for all requests (no multipart/form-data). Specify output format via <code className="text-gray-300">output_format</code> field or <code className="text-gray-300">Accept</code> header.
      </div>
    </>
  );
}

function BatchGeneration() {
  return (
    <>
      <SectionTitle>Batch Generation</SectionTitle>
      <p className="text-sm text-gray-400">
        Generate multiple tracks in one request. Each item in the batch gets its own generation ID.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="POST" path="/api/v1/music/batch" desc="Submit batch generation" />
        <Endpoint method="GET" path="/api/v1/music/batch/{batch_id}" desc="Poll batch status" />
        <Endpoint method="GET" path="/api/v1/music/batch/{batch_id}/download" desc="Download batch as ZIP" />
      </div>
      <Code>{`# Submit a batch
curl -X POST ${BASE}/api/v1/music/batch \\
  -H "Content-Type: application/json" \\
  -d '{
    "items": [
      {
        "config": {
          "caption": "Chill lo-fi beat",
          "genre": "Lo-Fi",
          "tempo": "85",
          "duration": 120
        }
      },
      {
        "config": {
          "caption": "Upbeat dance track",
          "genre": "Electronic",
          "tempo": "128",
          "duration": 180
        }
      }
    ]
  }'
# Response: { "batch_id": "batch_xyz", "total": 2 }

# Poll status
curl ${BASE}/api/v1/music/batch/batch_xyz
# { "batch_id": "batch_xyz", "status": "processing", "completed": 1, "total": 2 }

# Download when complete
curl ${BASE}/api/v1/music/batch/batch_xyz/download -o batch.zip`}</Code>
    </>
  );
}

function AudioFormats() {
  return (
    <>
      <SectionTitle>Audio Formats &amp; Streaming</SectionTitle>
      <p className="text-sm text-gray-400">
        Music generation supports multiple audio formats. Specify via <code className="text-gray-300">output_format</code> in the config
        or via the <code className="text-gray-300">Accept</code> header.
      </p>
      <table className="w-full text-sm mt-3">
        <thead>
          <tr className="text-left text-xs text-gray-500 uppercase">
            <th className="pb-2">Format</th><th className="pb-2">MIME Type</th><th className="pb-2">Use Case</th>
          </tr>
        </thead>
        <tbody className="text-gray-400">
          <tr><td className="py-1 text-gray-200">mp3</td><td>audio/mpeg</td><td>Default, best compatibility</td></tr>
          <tr><td className="py-1 text-gray-200">wav</td><td>audio/wav</td><td>Uncompressed, highest quality</td></tr>
          <tr><td className="py-1 text-gray-200">ogg</td><td>audio/ogg</td><td>Open source, good compression</td></tr>
          <tr><td className="py-1 text-gray-200">flac</td><td>audio/flac</td><td>Lossless compression</td></tr>
        </tbody>
      </table>
      <h3 className="text-sm font-semibold mt-6 mb-2 text-gray-300">Range Request Support</h3>
      <p className="text-sm text-gray-400 mb-2">
        All audio endpoints support HTTP range requests for streaming and seeking.
      </p>
      <Code>{`# Request specific byte range (for streaming players)
curl ${BASE}/api/v1/music/generate/gen_abc123/audio \\
  -H "Range: bytes=0-1023" \\
  -H "Accept: audio/wav" \\
  --output-dir partial.wav

# Or specify format via Accept header
curl ${BASE}/api/v1/music/generate/gen_abc123/audio \\
  -H "Accept: audio/ogg" \\
  -o song.ogg`}</Code>
      <h3 className="text-sm font-semibold mt-6 mb-2 text-gray-300">Waveform Preview</h3>
      <p className="text-sm text-gray-400 mb-2">
        Get a lightweight waveform image for UI preview without downloading the full audio.
      </p>
      <Code>{`# Get waveform preview (PNG)
curl ${BASE}/api/v1/music/generate/gen_abc123/waveform \\
  -o waveform.png`}</Code>
    </>
  );
}

function GradioApi() {
  return (
    <>
      <SectionTitle>Gradio API (Direct Access)</SectionTitle>
      <p className="text-sm text-gray-400">
        ACE-Step also exposes a Gradio API at port 7860 for direct access. The Stack API above is preferred for
        programmatic use, but Gradio is useful for advanced workflows not yet wrapped by Stack.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="GET" path="/gradio_api/info" desc="List Gradio endpoints and schemas" />
        <Endpoint method="POST" path="/gradio_api/call/{endpoint}" desc="Submit job, returns event_id" />
        <Endpoint method="GET" path="/gradio_api/call/{endpoint}/{event_id}" desc="Stream SSE results" />
      </div>
      <div className="rounded-lg border border-violet-500/20 bg-violet-500/5 p-3 mt-3 text-xs text-violet-300">
        <strong>Note:</strong> The Gradio API uses SSE for async operations. Endpoint names and schemas are dynamic —
        always query <code className="text-blue-400">/gradio_api/info</code> first.
      </div>
    </>
  );
}

function FullWorkflow() {
  return (
    <>
      <SectionTitle>Complete Workflow</SectionTitle>
      <Code>{`import requests, time

BASE = "${BASE}"

# 1. Generate music (auto-starts ACE-Step if needed)
resp = requests.post(f"{BASE}/api/v1/music/generate", json={
    "config": {
        "caption": "A chill lo-fi hip hop beat with vinyl crackle",
        "lyrics": "[Instrumental]",
        "genre": "Lo-Fi",
        "tempo": "85",
        "mood": "Chill",
        "duration": 120,
        "instrumental": True,
        "output_format": "flac"
    }
})
gen_id = resp.json()["id"]
print(f"Started: {gen_id}")

# 2. Poll until done (check for queue status)
while True:
    status = requests.get(f"{BASE}/api/v1/music/generate/{gen_id}").json()
    print(f"Status: {status['status']}")
    if status.get("queue_position"):
        print(f"Queue position: {status['queue_position']}, ETA: {status.get('queue_eta_seconds', 'unknown')}s")
    if status["status"] in ("completed", "failed"):
        break
    time.sleep(5)

# 3. Download audio
if status["status"] == "completed":
    audio = requests.get(f"{BASE}/api/v1/music/generate/{gen_id}/audio")
    with open("song.flac", "wb") as f:
        f.write(audio.content)
    print(f"Saved song.flac (generated in {status.get('generation_time_seconds', 'unknown')}s)")

    # Get waveform preview
    waveform = requests.get(f"{BASE}/api/v1/music/generate/{gen_id}/waveform")
    with open("waveform.png", "wb") as f:
        f.write(waveform.content)
    print("Saved waveform.png")`}</Code>
    </>
  );
}
