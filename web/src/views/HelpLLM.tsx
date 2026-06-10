const BASE = '';

export function HelpLLM({ onBack }: { onBack: () => void }) {
  return (
    <div className="mx-auto max-w-4xl space-y-10">
      <BackHeader onBack={onBack} title="LLM Services" sub="vLLM Backend" />
      <Intro />
      <ProxyRoutes />
      <Lifecycle />
      <OpenAiApi />
      <Streaming />
      <FullWorkflow />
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
        <p className="text-xs text-blue-400/70 font-medium uppercase tracking-widest">{sub}</p>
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
        Large language models are served via <strong className="text-gray-200">vLLM</strong>, which exposes an{' '}
        <strong className="text-gray-200">OpenAI-compatible API</strong>. This means any client library built for the OpenAI API
        (Python <code>openai</code>, JavaScript, curl) works with Stack's LLM endpoints with minimal changes.
      </p>
      <p>
        Stack manages the model lifecycle — starting, stopping, and memory budgeting. Once a model is running,
        you talk to it through vLLM's standard API on the assigned port.
      </p>
      <div className="grid grid-cols-2 gap-3">
        <div className="rounded-lg border border-gray-800 bg-gray-900 p-3">
          <div className="text-xs text-gray-500 uppercase tracking-wide">Stack Control Plane</div>
          <div className="mt-1 text-gray-300 font-medium">Start, stop, memory management</div>
          <div className="text-xs text-gray-500">Port 8080 — /api/v1/models/*</div>
        </div>
        <div className="rounded-lg border border-gray-800 bg-gray-900 p-3">
          <div className="text-xs text-gray-500 uppercase tracking-wide">vLLM Inference</div>
          <div className="mt-1 text-gray-300 font-medium">OpenAI-compatible API</div>
          <div className="text-xs text-gray-500">Dynamic port — /v1/chat/completions, /v1/completions</div>
        </div>
      </div>
    </div>
  );
}

function ProxyRoutes() {
  return (
    <>
      <SectionTitle>Stack LLM Proxy</SectionTitle>
      <p className="text-sm text-gray-400">
        Stack proxies LLM requests through its own API, so you don't need to know the vLLM port.
        These routes forward to the LLM service on port 8000 and support streaming.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="POST" path="/api/v1/llm/v1/chat/completions" desc="Standard chat completion (proxied)" />
        <Endpoint method="POST" path="/api/v1/llm/v1/thinking/chat/completions" desc="Thinking mode — extended reasoning" />
        <Endpoint method="POST" path="/api/v1/llm/v1/fast/chat/completions" desc="Fast mode — quick responses" />
        <Endpoint method="POST" path="/api/v1/llm/v1/completions" desc="Text completion (proxied)" />
        <Endpoint method="GET" path="/api/v1/llm/v1/models" desc="List available LLM models" />
      </div>
      <Code>{`# Via Stack proxy (no need to know the vLLM port)
curl -X POST ${BASE}/api/v1/llm/v1/chat/completions \\
  -H "Content-Type: application/json" \\
  -d '{
    "model": "qwen3-32b-q4",
    "messages": [{"role": "user", "content": "Hello!"}],
    "stream": true
  }'

# Thinking mode for complex reasoning
curl -X POST ${BASE}/api/v1/llm/v1/thinking/chat/completions \\
  -H "Content-Type: application/json" \\
  -d '{
    "model": "qwen3-32b-q4",
    "messages": [{"role": "user", "content": "Solve this step by step..."}]
  }'`}</Code>
    </>
  );
}

function Lifecycle() {
  return (
    <>
      <SectionTitle>Model Lifecycle</SectionTitle>
      <p className="text-sm text-gray-400">
        LLM models are discovered from <code className="text-blue-400">/home/swhite/models/llm/</code> and managed through Stack's model API.
      </p>
      <div className="space-y-1 mt-3">
        <Endpoint method="GET" path="/api/v1/models" desc="List all models (filter by type=llm)" />
        <Endpoint method="GET" path="/api/v1/models/{id}" desc="Get model details including endpoint URL" />
        <Endpoint method="POST" path="/api/v1/models/{id}/start" desc="Start model (loads into GPU via vLLM)" />
        <Endpoint method="POST" path="/api/v1/models/{id}/stop" desc="Stop model (releases VRAM)" />
        <Endpoint method="POST" path="/api/v1/models/{id}/restart" desc="Restart model" />
      </div>
      <Code>{`# List LLM models
curl ${BASE}/api/v1/models | jq '.[] | select(.type=="llm") | {id, name, status, estimated_vram}'

# Start a model (e.g., Qwen3 32B Q4)
curl -X POST ${BASE}/api/v1/models/qwen3-32b-q4/start

# Check model status and get endpoint
curl ${BASE}/api/v1/models/qwen3-32b-q4
# Response: { "id": "qwen3-32b-q4", "status": "running", "endpoint": "http://localhost:8100", ... }

# Stop when done
curl -X POST ${BASE}/api/v1/models/qwen3-32b-q4/stop`}</Code>
    </>
  );
}

function OpenAiApi() {
  return (
    <>
      <SectionTitle>OpenAI-Compatible API</SectionTitle>
      <p className="text-sm text-gray-400">
        Once running, vLLM serves an OpenAI-compatible API. Use the model's endpoint as the <code className="text-gray-300">base_url</code>{' '}
        and any model name (vLLM ignores the model field but requires it).
      </p>
      <Code>{`# Chat completion (the primary endpoint)
curl -X POST http://localhost:8100/v1/chat/completions \\
  -H "Content-Type: application/json" \\
  -d '{
    "model": "qwen3-32b-q4",
    "messages": [
      {"role": "system", "content": "You are a helpful assistant."},
      {"role": "user", "content": "Explain quantum computing in one paragraph."}
    ],
    "temperature": 0.7,
    "max_tokens": 512
  }'

# Text completion
curl -X POST http://localhost:8100/v1/completions \\
  -H "Content-Type: application/json" \\
  -d '{
    "model": "qwen3-32b-q4",
    "prompt": "The capital of France is",
    "max_tokens": 32
  }'

# List available models (vLLM endpoint)
curl http://localhost:8100/v1/models`}</Code>

      <h3 className="text-sm font-semibold mt-6 mb-2 text-gray-300">Using the OpenAI Python SDK</h3>
      <Code>{`from openai import OpenAI

# Point to Stack's vLLM instance
client = OpenAI(
    base_url="http://localhost:8100/v1",
    api_key="not-needed"  # vLLM doesn't require auth
)

response = client.chat.completions.create(
    model="qwen3-32b-q4",
    messages=[
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Write a haiku about programming."}
    ],
    temperature=0.7,
    max_tokens=200,
)
print(response.choices[0].message.content)`}</Code>
    </>
  );
}

function Streaming() {
  return (
    <>
      <SectionTitle>Streaming Responses</SectionTitle>
      <p className="text-sm text-gray-400">
        vLLM supports streaming for both chat and text completions. Set <code className="text-gray-300">"stream": true</code>.
      </p>
      <Code>{`# Streaming chat completion
curl -X POST http://localhost:8100/v1/chat/completions \\
  -H "Content-Type: application/json" \\
  -d '{
    "model": "qwen3-32b-q4",
    "messages": [{"role": "user", "content": "Count to 10"}],
    "stream": true
  }'

# Each chunk is SSE:
# data: {"choices":[{"delta":{"content":"1"}}]}
# data: {"choices":[{"delta":{"content":", 2"}}]}
# ...
# data: [DONE]`}</Code>
      <Code>{`# Python streaming
from openai import OpenAI

client = OpenAI(base_url="http://localhost:8100/v1", api_key="not-needed")

stream = client.chat.completions.create(
    model="qwen3-32b-q4",
    messages=[{"role": "user", "content": "Tell me a story"}],
    stream=True,
)
for chunk in stream:
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="")`}</Code>
    </>
  );
}

function FullWorkflow() {
  return (
    <>
      <SectionTitle>Complete Integration Workflow</SectionTitle>
      <Code>{`import requests, time
from openai import OpenAI

STACK = "http://localhost:8080"
MODEL_ID = "qwen3-32b-q4"

# 1. Start the model
r = requests.post(f"{STACK}/api/v1/models/{MODEL_ID}/start")
print("Starting:", r.json()["status"])

# 2. Wait for it to be ready
while True:
    model = requests.get(f"{STACK}/api/v1/models/{MODEL_ID}").json()
    if model["status"] == "running":
        endpoint = model["endpoint"]
        break
    time.sleep(3)

print(f"Model ready at: {endpoint}")

# 3. Use it with the OpenAI SDK
client = OpenAI(base_url=f"{endpoint}/v1", api_key="not-needed")
response = client.chat.completions.create(
    model=MODEL_ID,
    messages=[{"role": "user", "content": "Hello!"}],
    max_tokens=100,
)
print(response.choices[0].message.content)

# 4. Clean up
requests.post(f"{STACK}/api/v1/models/{MODEL_ID}/stop")
print("Stopped.")`}</Code>
    </>
  );
}

function MemoryPlanning() {
  return (
    <>
      <SectionTitle>Memory Planning</SectionTitle>
      <p className="text-sm text-gray-400">
        LLMs are memory-intensive. Use the evaluate endpoint before starting to avoid OOM errors.
      </p>
      <Code>{`# Check if a model fits
curl -X POST ${BASE}/api/v1/evaluate \\
  -H "Content-Type: application/json" \\
  -d '{"model_id": "qwen3-32b-q4"}'

# If there's a conflict, create a plan to swap models
curl -X POST ${BASE}/api/v1/plan \\
  -H "Content-Type: application/json" \\
  -d '{
    "actions": [
      {"action": "stop", "model_id": "ace-step"},
      {"action": "start", "model_id": "qwen3-32b-q4"}
    ]
  }'
# Response: { "plan_id": "abc123", "feasible": true, ... }

# Execute the plan
curl -X POST ${BASE}/api/v1/execute \\
  -H "Content-Type: application/json" \\
  -d '{"plan_id": "abc123"}'`}</Code>
      <div className="space-y-1 mt-3">
        <Endpoint method="POST" path="/api/v1/evaluate" desc="Check memory feasibility for a model" />
        <Endpoint method="POST" path="/api/v1/plan" desc="Create a multi-action plan" />
        <Endpoint method="POST" path="/api/v1/execute" desc="Execute a plan" />
      </div>
    </>
  );
}
