const BASE = 'http://localhost:8080';

export function HelpImage({ onBack }: { onBack: () => void }) {
  return (
    <div className="mx-auto max-w-4xl space-y-10">
      <BackHeader onBack={onBack} title="Image Generation" sub="Diffusers Backend" />
      <Intro />
      <Lifecycle />
      <ModelManagement />
      <Inference />
      <Workflow />
      <MemoryPlanning />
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
        <p className="text-xs text-pink-400/70 font-medium uppercase tracking-widest">{sub}</p>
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
        Stack manages image generation models through its model lifecycle system. Models like{' '}
        <strong className="text-gray-200">Flux Dev (FP8)</strong> use the <strong className="text-gray-200">Diffusers</strong> backend
        and are discovered automatically from the watched model paths.
      </p>
      <p>
        Unlike voice services which have dedicated API endpoints, image models are generic model processes. Stack handles start/stop
        and memory budgeting, but inference is done through the model's own HTTP endpoint once running.
      </p>
      <div className="rounded-lg border border-gray-800 bg-gray-900 p-3">
        <div className="text-xs text-gray-500 uppercase tracking-wide">How It Works</div>
        <ol className="mt-2 space-y-1 text-gray-300">
          <li>1. Models are discovered from <code className="text-blue-400">/home/swhite/models/image/</code></li>
          <li>2. Start a model via Stack API (memory is budgeted automatically)</li>
          <li>3. The model launches its own HTTP server on an assigned port</li>
          <li>4. Send inference requests to that port</li>
          <li>5. Stop the model to free VRAM</li>
        </ol>
      </div>
    </div>
  );
}

function Lifecycle() {
  return (
    <>
      <SectionTitle>Model Lifecycle</SectionTitle>
      <p className="text-sm text-gray-400">
        All image models are managed through Stack's generic model API.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="GET" path="/api/v1/models" desc="List all models (filter by type=image_gen)" />
        <Endpoint method="GET" path="/api/v1/models/{id}" desc="Get model details (VRAM, status, endpoint)" />
        <Endpoint method="POST" path="/api/v1/models/{id}/start" desc="Start model (allocates VRAM, launches process)" />
        <Endpoint method="POST" path="/api/v1/models/{id}/stop" desc="Stop model (releases VRAM)" />
        <Endpoint method="POST" path="/api/v1/models/{id}/restart" desc="Restart model" />
      </div>
      <Code>{`# List available image models
curl ${BASE}/api/v1/models | jq '.[] | select(.type=="image_gen")'

# Start Flux Dev
curl -X POST ${BASE}/api/v1/models/flux-dev-fp8/start
# Response includes endpoint URL:
# { "status": "started", "model": { "endpoint": "http://localhost:8100", ... } }

# Check status
curl ${BASE}/api/v1/models/flux-dev-fp8

# Stop when done
curl -X POST ${BASE}/api/v1/models/flux-dev-fp8/stop`}</Code>
    </>
  );
}

function ModelManagement() {
  return (
    <>
      <SectionTitle>Discovery &amp; Registration</SectionTitle>
      <div className="space-y-1">
        <Endpoint method="POST" path="/api/v1/registry/scan" desc="Trigger model discovery scan" />
      </div>
      <p className="text-sm text-gray-400 mt-2">
        Models in watched directories are discovered automatically every 60 seconds, or on demand via the scan endpoint.
        Each model's <code className="text-gray-300">config.yaml</code> overrides section controls backend selection and parameters.
      </p>
      <Code>{`# config.yaml model overrides example:
models:
  overrides:
    flux-dev-fp8:
      backend: diffusers
      priority: 7

# Trigger a manual scan
curl -X POST ${BASE}/api/v1/registry/scan
# Response: { "scanned": 5, "models": ["flux-dev-fp8", ...] }`}</Code>
    </>
  );
}

function Inference() {
  return (
    <>
      <SectionTitle>Inference</SectionTitle>
      <p className="text-sm text-gray-400">
        Once a model is running, its HTTP endpoint is available for inference. The exact API depends on the model's runner script.
        For Diffusers-based models, the endpoint typically accepts a JSON prompt and returns an image.
      </p>
      <Code>{`# After starting a model, get its endpoint:
MODEL_EP=$(curl -s ${BASE}/api/v1/models/flux-dev-fp8 | jq -r '.endpoint')
echo "Model running at: $MODEL_EP"

# Check the model's health
curl $MODEL_EP/health

# Generate an image (Diffusers server pattern):
curl -X POST $MODEL_EP/generate \\
  -H "Content-Type: application/json" \\
  -d '{
    "prompt": "A majestic mountain landscape at sunset, oil painting style",
    "negative_prompt": "blurry, low quality",
    "width": 1024,
    "height": 1024,
    "num_inference_steps": 28,
    "guidance_scale": 3.5
  }' \\
  -o output.png

# The exact request schema depends on the model's runner.
# Check the model's /docs or /openapi.json endpoint for details.`}</Code>
      <div className="rounded-lg border border-gray-800 bg-gray-900 p-3 mt-3 text-xs text-gray-400">
        <strong className="text-gray-300">Note:</strong> The inference API schema is defined by the model's runner script, not by Stack.
        Stack manages the lifecycle and provides the endpoint URL. To discover the exact inference parameters, query the model's
        own <code className="text-blue-400">/docs</code> or <code className="text-blue-400">/openapi.json</code> endpoint once it's running.
      </div>
    </>
  );
}

function Workflow() {
  return (
    <>
      <SectionTitle>Complete Workflow</SectionTitle>
      <Code>{`# Step 1: Discover image models
curl ${BASE}/api/v1/models | jq '.[] | select(.type=="image_gen") | {id, name, status, estimated_vram}'

# Step 2: Check memory availability
curl ${BASE}/api/v1/system/status | jq '.memory'

# Step 3: Start the model
curl -X POST ${BASE}/api/v1/models/flux-dev-fp8/start

# Step 4: Wait for it to be ready (poll)
while true; do
  STATUS=$(curl -s ${BASE}/api/v1/models/flux-dev-fp8 | jq -r '.status')
  [ "$STATUS" = "running" ] && break
  sleep 3
done

# Step 5: Get the endpoint
EP=$(curl -s ${BASE}/api/v1/models/flux-dev-fp8 | jq -r '.endpoint')

# Step 6: Generate
curl -X POST "$EP/generate" \\
  -H "Content-Type: application/json" \\
  -d '{"prompt": "Cyberpunk cityscape at night"}' \\
  -o cyberpunk.png

# Step 7: Clean up
curl -X POST ${BASE}/api/v1/models/flux-dev-fp8/stop`}</Code>
    </>
  );
}

function MemoryPlanning() {
  return (
    <>
      <SectionTitle>Memory Planning</SectionTitle>
      <p className="text-sm text-gray-400">
        Before starting a model, you can evaluate whether it fits in available memory. This is useful for automation.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="POST" path="/api/v1/evaluate" desc="Dry-run: check if a model fits in memory" />
        <Endpoint method="POST" path="/api/v1/plan" desc="Create a multi-action plan (start/stop multiple models)" />
        <Endpoint method="POST" path="/api/v1/execute" desc="Execute a previously created plan" />
      </div>
      <Code>{`# Evaluate before starting
curl -X POST ${BASE}/api/v1/evaluate \\
  -H "Content-Type: application/json" \\
  -d '{"model_id": "flux-dev-fp8"}'
# Response: { "feasible": true, "required_memory_gb": 12.0, "available_memory_gb": 45.2 }

# If not feasible, the response includes conflicts and alternatives:
# {
#   "feasible": false,
#   "conflicts": [{"model_id": "ace-step", "memory_reclaim_gb": 13.0, "priority": 5}],
#   "alternatives": [{"model_id": "sdxl-turbo", "required_memory_gb": 6.0, "feasible": true}]
# }`}</Code>
    </>
  );
}
