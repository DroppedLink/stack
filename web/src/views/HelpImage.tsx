const BASE = 'http://localhost:8080';

export function HelpImage({ onBack }: { onBack: () => void }) {
  return (
    <div className="mx-auto max-w-4xl space-y-10">
      <BackHeader onBack={onBack} title="Image Generation" sub="Flux Dev (FP8)" />
      <Intro />
      <Generation />
      <ImageConfigReference />
      <StatusAndImages />
      <Presets />
      <HistoryAndFilters />
      <Loras />
      <BatchGeneration />
      <ScheduledGeneration />
      <ExternalApi />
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
        Image generation is powered by <strong className="text-gray-200">Flux Dev (FP8)</strong>, a state-of-the-art diffusion model
        running through the <strong className="text-gray-200">Diffusers</strong> backend. Stack provides a complete REST API
        for text-to-image generation, with LoRA support, multiple output formats, presets, and a persistent history gallery.
      </p>
      <div className="rounded-lg border border-gray-800 bg-gray-900 p-3">
        <div className="text-xs text-gray-500 uppercase tracking-wide">Flux Dev (FP8)</div>
        <div className="mt-1 text-gray-300 font-medium">~16 GB VRAM</div>
        <div className="text-xs text-gray-500">Auto-starts when you hit the generate endpoint. Model-agnostic design works with SDXL, SD3, etc.</div>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div className="rounded-lg border border-gray-800 bg-gray-900 p-3">
          <div className="text-xs text-gray-500 uppercase tracking-wide">Stack API</div>
          <div className="mt-1 text-gray-300 font-medium">REST endpoints for generation</div>
          <div className="text-xs text-gray-500">/api/v1/image/* — auto-start, status, images</div>
        </div>
        <div className="rounded-lg border border-gray-800 bg-gray-900 p-3">
          <div className="text-xs text-gray-500 uppercase tracking-wide">External API</div>
          <div className="mt-1 text-gray-300 font-medium">Programmatic access with key auth</div>
          <div className="text-xs text-gray-500">/api/v1/image/external/* — JSON, Bearer token</div>
        </div>
      </div>
    </div>
  );
}

function Generation() {
  return (
    <>
      <SectionTitle>Generation</SectionTitle>
      <p className="text-sm text-gray-400">
        Submit a generation request with an ImageConfig object. The service auto-starts if not running.
        Returns a generation ID immediately — poll the status endpoint until complete, then fetch images.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="POST" path="/api/v1/image/generate" desc="Start image generation (auto-starts Flux Dev)" />
        <Endpoint method="GET" path="/api/v1/image/generate/{id}" desc="Poll generation status" />
        <Endpoint method="GET" path="/api/v1/image/generate/{id}/image/{index}" desc="Get image file (format conversion via Pillow)" />
        <Endpoint method="GET" path="/api/v1/image/generate/{id}/thumbnail/{index}" desc="Get 256px thumbnail for gallery views" />
      </div>
      <Code>{`# Generate an image
curl -X POST ${BASE}/api/v1/image/generate \\
  -H "Content-Type: application/json" \\
  -d '{
    "config": {
      "prompt": "A majestic mountain landscape at sunset, oil painting style",
      "negative_prompt": "blurry, low quality",
      "width": 1024,
      "height": 1024,
      "num_inference_steps": 28,
      "guidance_scale": 3.5,
      "output_format": "png"
    }
  }'
# Response: {"status": "started", "id": "img_abc123"}

# Poll until completed
curl ${BASE}/api/v1/image/generate/img_abc123
# {"id": "img_abc123", "status": "completed", "image_paths": [...],
#  "generation_time_seconds": 12.5}

# Get the image
curl ${BASE}/api/v1/image/generate/img_abc123/image/0 -o output.png

# Get as different format (converted via Pillow)
curl "${BASE}/api/v1/image/generate/img_abc123/image/0?output_format=webp" -o output.webp

# Get thumbnail for gallery
curl ${BASE}/api/v1/image/generate/img_abc123/thumbnail/0 -o thumb.png`}</Code>
    </>
  );
}

function ImageConfigReference() {
  return (
    <>
      <SectionTitle>ImageConfig Reference</SectionTitle>
      <p className="text-sm text-gray-400">
        All generation parameters are passed in the <code className="text-gray-300">config</code> object.
        The system is model-agnostic — defaults adjust per pipeline type.
      </p>
      <table className="w-full text-sm mt-3">
        <thead>
          <tr className="text-left text-xs text-gray-500 uppercase">
            <th className="pb-2">Field</th><th className="pb-2">Type</th><th className="pb-2">Default</th><th className="pb-2">Description</th>
          </tr>
        </thead>
        <tbody className="text-gray-400">
          <tr><td className="py-1 text-gray-200">prompt</td><td>string</td><td>""</td><td>Image description <strong className="text-amber-400">(required)</strong></td></tr>
          <tr><td className="py-1 text-gray-200">negative_prompt</td><td>string</td><td>""</td><td>What to exclude from generation</td></tr>
          <tr><td className="py-1 text-gray-200">width</td><td>int</td><td>1024</td><td>Image width (64-aligned)</td></tr>
          <tr><td className="py-1 text-gray-200">height</td><td>int</td><td>1024</td><td>Image height (64-aligned)</td></tr>
          <tr><td className="py-1 text-gray-200">num_inference_steps</td><td>int</td><td>28</td><td>Diffusion steps (1-100)</td></tr>
          <tr><td className="py-1 text-gray-200">guidance_scale</td><td>float</td><td>3.5</td><td>CFG guidance (0-50)</td></tr>
          <tr><td className="py-1 text-gray-200">seed</td><td>int|null</td><td>null</td><td>Reproducible when set (enables caching)</td></tr>
          <tr><td className="py-1 text-gray-200">num_images</td><td>int</td><td>1</td><td>Number of images (1-4)</td></tr>
          <tr><td className="py-1 text-gray-200">lora_name</td><td>string</td><td>""</td><td>LoRA style model name</td></tr>
          <tr><td className="py-1 text-gray-200">lora_strength</td><td>float</td><td>1.0</td><td>LoRA strength (0.0-1.0)</td></tr>
          <tr><td className="py-1 text-gray-200">output_format</td><td>string</td><td>"png"</td><td>Image format: png, jpeg, webp</td></tr>
          <tr><td className="py-1 text-gray-200">scheduler</td><td>string</td><td>""</td><td>Optional scheduler override</td></tr>
        </tbody>
      </table>
    </>
  );
}

function StatusAndImages() {
  return (
    <>
      <SectionTitle>Status &amp; Image Retrieval</SectionTitle>
      <p className="text-sm text-gray-400">
        Generation is asynchronous. The status flows through <code className="text-gray-300">pending</code> &rarr;{' '}
        <code className="text-gray-300">generating</code> &rarr; <code className="text-gray-300">completed</code> (or{' '}
        <code className="text-gray-300">failed</code>). Images are available once completed.
      </p>
      <Code>{`# Poll status
curl ${BASE}/api/v1/image/generate/img_abc123
# {"status": "completed", "image_paths": ["/tmp/stack_img_xxx.png"],
#  "generation_time_seconds": 12.5, "config": {...}}

# Get image (original format)
curl ${BASE}/api/v1/image/generate/img_abc123/image/0 -o image.png

# Get image in different format (Pillow conversion)
curl "${BASE}/api/v1/image/generate/img_abc123/image/0?output_format=jpeg" -o image.jpg

# Get thumbnail (256px longest side)
curl ${BASE}/api/v1/image/generate/img_abc123/thumbnail/0 -o thumb.png`}</Code>
      <div className="rounded-lg border border-gray-800 bg-gray-900 p-3 mt-3 text-xs text-gray-400">
        <strong className="text-gray-300">Tip:</strong> Format conversion is done server-side via Pillow (no ffmpeg subprocess).
        For multi-image generations, use index 0, 1, 2, or 3 to retrieve each image individually.
      </div>
    </>
  );
}

function Presets() {
  return (
    <>
      <SectionTitle>Presets</SectionTitle>
      <div className="space-y-1">
        <Endpoint method="GET" path="/api/v1/image/presets" desc="List saved presets" />
        <Endpoint method="POST" path="/api/v1/image/presets" desc="Create preset" />
        <Endpoint method="PATCH" path="/api/v1/image/presets/{id}" desc="Update preset" />
        <Endpoint method="DELETE" path="/api/v1/image/presets/{id}" desc="Delete preset" />
      </div>
      <Code>{`# Create a preset
curl -X POST ${BASE}/api/v1/image/presets \\
  -H "Content-Type: application/json" \\
  -d '{
    "name": "Landscape HD",
    "config": {
      "prompt": "",
      "width": 1024,
      "height": 768,
      "num_inference_steps": 28,
      "guidance_scale": 3.5,
      "output_format": "png"
    }
  }'

# List presets
curl ${BASE}/api/v1/image/presets`}</Code>
    </>
  );
}

function HistoryAndFilters() {
  return (
    <>
      <SectionTitle>History &amp; Filters</SectionTitle>
      <div className="space-y-1">
        <Endpoint method="GET" path="/api/v1/image/history" desc="List generation history with filters" />
        <Endpoint method="PATCH" path="/api/v1/image/history/{id}" desc="Star/tag a generation" />
        <Endpoint method="DELETE" path="/api/v1/image/history/{id}" desc="Delete generation + files" />
      </div>
      <p className="text-sm text-gray-400 mt-2">
        History supports SQL-level filtering via query parameters:
      </p>
      <table className="w-full text-sm mt-2">
        <thead>
          <tr className="text-left text-xs text-gray-500 uppercase">
            <th className="pb-2">Parameter</th><th className="pb-2">Type</th><th className="pb-2">Description</th>
          </tr>
        </thead>
        <tbody className="text-gray-400">
          <tr><td className="py-1 text-gray-200">search</td><td>string</td><td>Search in prompt text</td></tr>
          <tr><td className="py-1 text-gray-200">width</td><td>int</td><td>Filter by width</td></tr>
          <tr><td className="py-1 text-gray-200">height</td><td>int</td><td>Filter by height</td></tr>
          <tr><td className="py-1 text-gray-200">starred</td><td>bool</td><td>Only starred items</td></tr>
          <tr><td className="py-1 text-gray-200">date_from</td><td>ISO date</td><td>Filter from date</td></tr>
          <tr><td className="py-1 text-gray-200">date_to</td><td>ISO date</td><td>Filter until date</td></tr>
          <tr><td className="py-1 text-gray-200">limit</td><td>int</td><td>Page size (default 20)</td></tr>
          <tr><td className="py-1 text-gray-200">offset</td><td>int</td><td>Page offset</td></tr>
        </tbody>
      </table>
      <Code>{`# List history with filters
curl "${BASE}/api/v1/image/history?search=sunset&width=1024&starred=true"

# Paginate
curl "${BASE}/api/v1/image/history?limit=20&offset=40"

# Star a generation
curl -X PATCH ${BASE}/api/v1/image/history/img_abc123 \\
  -H "Content-Type: application/json" \\
  -d '{"starred": true, "tags": ["landscape", "sunset"]}'

# Delete a generation (removes image files too)
curl -X DELETE ${BASE}/api/v1/image/history/img_abc123`}</Code>
    </>
  );
}

function Loras() {
  return (
    <>
      <SectionTitle>LoRA Style Models</SectionTitle>
      <div className="space-y-1">
        <Endpoint method="GET" path="/api/v1/image/loras" desc="List available LoRA adapters" />
      </div>
      <p className="text-sm text-gray-400 mt-2">
        Each LoRA has <code className="text-gray-300">name</code>, <code className="text-gray-300">display_name</code>,{' '}
        <code className="text-gray-300">trigger_words</code>, <code className="text-gray-300">strength</code>, and{' '}
        <code className="text-gray-300">description</code>. LoRAs are discovered from{' '}
        <code className="text-gray-300">&lt;model_path&gt;/loras/</code> with optional meta.json support.
      </p>
      <Code>{`# List available LoRA adapters
curl ${BASE}/api/v1/image/loras
# [{name: "pixel_art", display_name: "Pixel Art", trigger_words: "pixel art style", ...}, ...]

# Use a LoRA in generation
curl -X POST ${BASE}/api/v1/image/generate \\
  -H "Content-Type: application/json" \\
  -d '{
    "config": {
      "prompt": "A fantasy castle in pixel art style",
      "lora_name": "pixel_art",
      "lora_strength": 0.8
    }
  }'`}</Code>
    </>
  );
}

function BatchGeneration() {
  return (
    <>
      <SectionTitle>Batch Generation</SectionTitle>
      <div className="space-y-1">
        <Endpoint method="POST" path="/api/v1/image/generate/batch" desc="Submit batch (up to 10 configs)" />
      </div>
      <Code>{`# Generate multiple images in one request
curl -X POST ${BASE}/api/v1/image/generate/batch \\
  -H "Content-Type: application/json" \\
  -d '{
    "items": [
      {"config": {"prompt": "Cyberpunk cityscape", "width": 1024, "height": 768}},
      {"config": {"prompt": "Serene forest path", "width": 768, "height": 1024}},
      {"config": {"prompt": "Underwater coral reef", "guidance_scale": 5.0}}
    ]
  }'
# Response: {"batch_id": "batch_xyz", "total": 3}`}</Code>
    </>
  );
}

function ScheduledGeneration() {
  return (
    <>
      <SectionTitle>Scheduled Generation</SectionTitle>
      <div className="space-y-1">
        <Endpoint method="POST" path="/api/v1/image/generate/scheduled" desc="Schedule generation for later" />
      </div>
      <p className="text-sm text-gray-400 mt-2">
        Schedule generation for a specific time. Persisted to DB — survives restarts.
      </p>
      <Code>{`# Schedule generation
curl -X POST ${BASE}/api/v1/image/generate/scheduled \\
  -H "Content-Type: application/json" \\
  -d '{
    "config": {
      "prompt": "Morning light through mountain pines",
      "scheduled_for": "2026-06-10T14:30:00Z"
    }
  }'
# Response: {"status": "scheduled", "id": "img_xyz", "scheduled_for": "2026-06-10T14:30:00Z"}`}</Code>
    </>
  );
}

function ExternalApi() {
  return (
    <>
      <SectionTitle>External API (for AI Agents)</SectionTitle>
      <p className="text-sm text-gray-400">
        The external endpoints accept JSON bodies and require Bearer token auth. Designed for programmatic access by AI agents and integrations.
        All endpoints are prefixed with <code className="text-gray-300">/api/v1/image/external/</code>.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="GET" path="/api/v1/image/external/health" desc="Check image generation availability" />
        <Endpoint method="GET" path="/api/v1/image/external/loras" desc="List LoRA adapters" />
        <Endpoint method="POST" path="/api/v1/image/external/generate" desc="JSON-based generation" />
        <Endpoint method="GET" path="/api/v1/image/external/generate/{id}" desc="Poll generation status" />
        <Endpoint method="GET" path="/api/v1/image/external/generate/{id}/image/{index}" desc="Get image (format conversion)" />
        <Endpoint method="POST" path="/api/v1/image/external/generate/batch" desc="Batch up to 10 configs" />
        <Endpoint method="GET" path="/api/v1/image/external/history" desc="List history with filters" />
      </div>
      <Code>{`# Check service health
curl ${BASE}/api/v1/image/external/health \\
  -H "Authorization: Bearer YOUR_API_KEY"
# Response: { "status": "ok", "model_loaded": true, "model_name": "flux-dev-fp8" }

# Generate image (JSON body)
curl -X POST ${BASE}/api/v1/image/external/generate \\
  -H "Authorization: Bearer YOUR_API_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{
    "config": {
      "prompt": "Cyberpunk cityscape at night, neon lights reflecting in puddles",
      "width": 1024,
      "height": 768,
      "output_format": "png"
    }
  }'
# Response: { "status": "started", "id": "img_abc123" }

# Get image
curl ${BASE}/api/v1/image/external/generate/img_abc123/image/0 \\
  -H "Authorization: Bearer YOUR_API_KEY" \\
  -o image.png

# Batch generation
curl -X POST ${BASE}/api/v1/image/external/generate/batch \\
  -H "Authorization: Bearer YOUR_API_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{"items": [{"config": {"prompt": "A sunset"}}, {"config": {"prompt": "A sunrise"}}]}'`}</Code>
      <div className="rounded-lg border border-cyan-500/20 bg-cyan-500/5 p-3 mt-3 text-xs text-cyan-300">
        <strong>Tip:</strong> The external API uses JSON for all requests. Specify output format via the{' '}
        <code className="text-gray-300">output_format</code> config field or <code className="text-gray-300">?output_format=</code> query parameter.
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

# 1. Generate an image (auto-starts Flux Dev if needed)
resp = requests.post(f"{BASE}/api/v1/image/generate", json={
    "config": {
        "prompt": "A majestic mountain landscape at sunset, oil painting",
        "negative_prompt": "blurry, low quality",
        "width": 1024,
        "height": 1024,
        "num_inference_steps": 28,
        "guidance_scale": 3.5,
        "output_format": "png"
    }
})
gen_id = resp.json()["id"]
print(f"Started: {gen_id}")

# 2. Poll until done
while True:
    status = requests.get(f"{BASE}/api/v1/image/generate/{gen_id}").json()
    print(f"Status: {status['status']}")
    if status["status"] in ("completed", "failed"):
        break
    time.sleep(2)

# 3. Download image
if status["status"] == "completed":
    img = requests.get(f"{BASE}/api/v1/image/generate/{gen_id}/image/0")
    with open("output.png", "wb") as f:
        f.write(img.content)
    print(f"Saved output.png (generated in {status.get('generation_time_seconds', 'unknown')}s)")

    # Get as JPEG
    img_jpg = requests.get(
        f"{BASE}/api/v1/image/generate/{gen_id}/image/0",
        params={"output_format": "jpeg"}
    )
    with open("output.jpg", "wb") as f:
        f.write(img_jpg.content)

# 4. Star and tag
requests.patch(
    f"{BASE}/api/v1/image/history/{gen_id}",
    json={"starred": True, "tags": ["landscape", "sunset"]}
)

# 5. Use a LoRA style model
resp = requests.post(f"{BASE}/api/v1/image/generate", json={
    "config": {
        "prompt": "A fantasy castle in pixel art style",
        "lora_name": "pixel_art",
        "lora_strength": 0.8
    }
})

# 6. External API with auth
resp = requests.post(
    f"{BASE}/api/v1/image/external/generate",
    headers={"Authorization": "Bearer YOUR_API_KEY"},
    json={"config": {"prompt": "Abstract geometric art"}}
)`}</Code>
    </>
  );
}
