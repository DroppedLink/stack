const BASE = 'http://localhost:8080';
const GRADIO = 'http://localhost:7860';

export function HelpMusic({ onBack }: { onBack: () => void }) {
  return (
    <div className="mx-auto max-w-4xl space-y-10">
      <BackHeader onBack={onBack} title="Music Generation" sub="ACE-Step 1.5" />
      <Intro />
      <Architecture />
      <Lifecycle />
      <GradioApi />
      <Capabilities />
      <PythonExample />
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
        <div className="text-xs text-gray-500 uppercase tracking-wide">ACE-Step 1.5 (Turbo)</div>
        <div className="mt-1 text-gray-300 font-medium">~13 GB VRAM (with LM)</div>
        <div className="text-xs text-gray-500">Uses PyTorch LM backend to avoid dual-vLLM memory conflicts on DGX Spark.</div>
      </div>
      <div className="rounded-lg border border-violet-500/20 bg-violet-500/5 p-3 text-xs text-violet-300">
        <strong>Important:</strong> ACE-Step uses its own Gradio web UI for interaction. Stack manages the service lifecycle
        (start, stop, health checks, memory budgeting), but the actual generation happens through the Gradio API at port 7860.
      </div>
    </div>
  );
}

function Architecture() {
  return (
    <>
      <SectionTitle>Architecture</SectionTitle>
      <div className="text-sm text-gray-400 space-y-3">
        <p>
          ACE-Step runs as a <strong className="text-gray-200">managed subprocess</strong>. Stack's supervisor launches the Gradio server,
          monitors it, and initializes the DiT model. The frontend embeds the Gradio UI via an iframe.
        </p>
        <div className="grid grid-cols-3 gap-3">
          <div className="rounded-lg border border-gray-800 bg-gray-900 p-3 text-center">
            <div className="text-xs text-gray-500 uppercase">Stack Runner</div>
            <div className="text-lg font-mono text-blue-400">:8003</div>
            <div className="text-xs text-gray-500">Lifecycle + health</div>
          </div>
          <div className="rounded-lg border border-gray-800 bg-gray-900 p-3 text-center">
            <div className="text-xs text-gray-500 uppercase">Gradio UI</div>
            <div className="text-lg font-mono text-violet-400">:7860</div>
            <div className="text-xs text-gray-500">Generation interface</div>
          </div>
          <div className="rounded-lg border border-gray-800 bg-gray-900 p-3 text-center">
            <div className="text-xs text-gray-500 uppercase">Gradio API</div>
            <div className="text-lg font-mono text-emerald-400">:7860/gradio_api</div>
            <div className="text-xs text-gray-500">Programmatic access</div>
          </div>
        </div>
      </div>
    </>
  );
}

function Lifecycle() {
  return (
    <>
      <SectionTitle>Service Lifecycle</SectionTitle>
      <p className="text-sm text-gray-400">
        Start and stop ACE-Step through Stack's model management API. The service automatically initializes the model on startup.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="POST" path="/api/v1/models/ace-step/start" desc="Start the service (allocates VRAM, launches Gradio)" />
        <Endpoint method="POST" path="/api/v1/models/ace-step/stop" desc="Stop and release VRAM" />
        <Endpoint method="GET" path="/api/v1/services/ace-step/health" desc="Check model loading status" />
      </div>
      <Code>{`# Start ACE-Step
curl -X POST ${BASE}/api/v1/models/ace-step/start
# Response: { "status": "started", "model": { "id": "ace-step", "status": "running", ... } }

# Check health (poll until model_loaded is true)
curl ${BASE}/api/v1/services/ace-step/health
# While initializing:
#   { "status": "initializing", "gradio_alive": true, "model_loaded": false }
# When ready:
#   { "status": "ok", "gradio_alive": true, "model_loaded": true, "gradio_port": 7860 }

# Stop when done
curl -X POST ${BASE}/api/v1/models/ace-step/stop`}</Code>
    </>
  );
}

function GradioApi() {
  return (
    <>
      <SectionTitle>Gradio API (Programmatic Access)</SectionTitle>
      <p className="text-sm text-gray-400">
        ACE-Step exposes a Gradio API that can be called programmatically. The API uses SSE (Server-Sent Events) for async operations.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="GET" path="/gradio_api/info" desc="List all available Gradio endpoints and their schemas" />
        <Endpoint method="POST" path="/gradio_api/call/{endpoint}" desc="Submit a job, returns event_id" />
        <Endpoint method="GET" path="/gradio_api/call/{endpoint}/{event_id}" desc="Stream SSE results" />
      </div>
      <Code>{`# 1. Discover available endpoints
curl ${GRADIO}/gradio_api/info | python3 -m json.tool

# 2. Call an endpoint (example: text-to-music generation)
# First, submit the job:
curl -X POST ${GRADIO}/gradio_api/call/generate_music \\
  -H "Content-Type: application/json" \\
  -d '{"data": ["An upbeat electronic dance track with heavy bass drops", ...]}'
# Response: { "event_id": "abc123" }

# 3. Stream the result via SSE:
curl ${GRADIO}/gradio_api/call/generate_music/abc123
# SSE stream:
# event: generating
# data: ...
# event: complete
# data: [{"path": "/tmp/generated.wav", ...}]`}</Code>
      <div className="rounded-lg border border-gray-800 bg-gray-900 p-3 mt-3 text-xs text-gray-400">
        <strong className="text-gray-300">Tip:</strong> The exact Gradio endpoint names and parameter schemas are dynamic. Always
        query <code className="text-blue-400">/gradio_api/info</code> first to discover the current endpoints. The available functions
        may change between ACE-Step versions.
      </div>
    </>
  );
}

function Capabilities() {
  const caps = [
    { name: 'text_to_music', desc: 'Generate music from text prompts. Describe genre, mood, instruments, tempo.' },
    { name: 'cover_generation', desc: 'Generate a cover version of a song from an audio reference.' },
    { name: 'repaint', desc: 'Modify specific aspects of an existing generation (change instruments, style).' },
    { name: 'vocal2bgm', desc: 'Extract background music from a vocal track.' },
    { name: 'track_separation', desc: 'Separate a mixed track into individual stems (vocals, drums, bass, etc.).' },
    { name: 'lora_training', desc: 'Fine-tune the model on custom music data for specific styles.' },
  ];
  return (
    <>
      <SectionTitle>Capabilities</SectionTitle>
      <div className="space-y-2">
        {caps.map((c) => (
          <div key={c.name} className="flex items-start gap-3 text-sm">
            <code className="shrink-0 rounded bg-violet-500/10 px-2 py-0.5 text-xs text-violet-300">{c.name}</code>
            <span className="text-gray-400">{c.desc}</span>
          </div>
        ))}
      </div>
    </>
  );
}

function PythonExample() {
  return (
    <>
      <SectionTitle>Integration Example</SectionTitle>
      <Code>{`import requests, time, json

BASE = "http://localhost:8080"
GRADIO = "http://localhost:7860"

# 1. Start the service
requests.post(f"{BASE}/api/v1/models/ace-step/start")

# 2. Wait for model to load
while True:
    r = requests.get(f"{BASE}/api/v1/services/ace-step/health")
    data = r.json()
    if data.get("model_loaded"):
        break
    time.sleep(5)

# 3. Discover Gradio endpoints
info = requests.get(f"{GRADIO}/gradio_api/info").json()
for name, ep in info.get("named_endpoints", {}).items():
    print(f"  {name}: {ep.get('parameters', {})}")

# 4. Generate music (adjust endpoint name and params from /info)
resp = requests.post(
    f"{GRADIO}/gradio_api/call/<endpoint_name>",
    json={"data": ["A chill lo-fi hip hop beat with vinyl crackle"]}
)
event_id = resp.json()["event_id"]

# 5. Stream the result
import sseclient
stream = requests.get(
    f"{GRADIO}/gradio_api/call/<endpoint_name>/{event_id}",
    stream=True
)
client = sseclient.SSEClient(stream)
for event in client.events():
    if event.event == "complete":
        result = json.loads(event.data)
        print("Generated:", result)
        break

# 6. Clean up
requests.post(f"{BASE}/api/v1/models/ace-step/stop")`}</Code>
    </>
  );
}
