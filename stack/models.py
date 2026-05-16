from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class ModelType(str, Enum):
    LLM = "llm"
    IMAGE_GEN = "image_gen"
    VOICE = "voice"
    MUSIC = "music"
    MULTIMODAL = "multimodal"


class Backend(str, Enum):
    VLLM = "vllm"
    LLAMACPP = "llamacpp"
    COMFYUI = "comfyui"
    DIFFUSERS = "diffusers"
    WHISPER = "whisper"
    ACESTEP = "acestep"
    CUSTOM = "custom"


class ModelStatus(str, Enum):
    AVAILABLE = "available"
    LOADING = "loading"
    RUNNING = "running"
    ERROR = "error"


class ModelInfo(BaseModel):
    id: str
    name: str
    type: ModelType
    path: str
    backend: Backend
    size_disk: int = 0
    estimated_vram: int = 0
    quantization: str = ""
    parameters: str = ""
    status: ModelStatus = ModelStatus.AVAILABLE
    endpoint: str = ""
    priority: int = 5
    capabilities: list[str] = []


class MemoryState(BaseModel):
    total_gb: float
    available_gb: float
    used_by_models_gb: float
    system_reserved_gb: float
    usable_pool_gb: float


class RunningModel(BaseModel):
    id: str
    type: str
    memory_used_gb: float
    endpoint: str
    uptime_seconds: int
    requests_served: int = 0


class HardwareInfo(BaseModel):
    gpu: str = "NVIDIA GB10"
    compute_capability: str = "sm_121"
    cuda_version: str = "13.0"
    cpu_cores: int = 20
    architecture: str = "aarch64"


class Capabilities(BaseModel):
    chat_completion: bool = False
    image_generation: bool = False
    speech_to_text: bool = False
    text_to_speech: bool = False
    voice_cloning: bool = False
    vision: bool = False


class SystemStatus(BaseModel):
    memory: MemoryState
    running_models: list[RunningModel]
    capabilities: Capabilities
    hardware: HardwareInfo


class EvaluateRequest(BaseModel):
    action: str = "start"
    model_id: str


class ConflictInfo(BaseModel):
    model_id: str
    memory_reclaim_gb: float
    priority: int


class AlternativeInfo(BaseModel):
    model_id: str
    required_memory_gb: float
    feasible: bool
    note: str = ""


class EvaluateResponse(BaseModel):
    feasible: bool
    required_memory_gb: float
    available_memory_gb: float
    conflicts: list[ConflictInfo] = []
    alternatives: list[AlternativeInfo] = []


class PlanRequest(BaseModel):
    actions: list[dict]


class PlanResponse(BaseModel):
    plan_id: str
    actions: list[dict]
    feasible: bool
    required_memory_gb: float
    available_memory_gb: float


class ExecuteRequest(BaseModel):
    plan_id: str


class GenerationRecord(BaseModel):
    id: str
    text: str
    preset_id: str | None = None
    ref_text: str = ""
    params: dict = {}
    audio_path: str | None = None
    created_at: str = ""
    starred: bool = False
    duration_seconds: float = 0
    tags: list[str] = []


class PronunciationEntry(BaseModel):
    id: str
    word: str
    replacement: str
    description: str = ""
    created_at: str = ""


class VllmStats(BaseModel):
    requests_running: int = 0
    requests_waiting: int = 0
    requests_preempted: int = 0
    requests_completed_total: int = 0
    prompt_tokens_total: int = 0
    generation_tokens_total: int = 0
    kv_cache_usage_percent: float = 0.0
    gpu_memory_bytes: int = 0
    avg_ttft_seconds: float = 0.0
    avg_e2e_seconds: float = 0.0
    fetched_at: float = 0.0


class RequestLogEntry(BaseModel):
    timestamp: float
    mode: str
    prompt_preview: str
    response_preview: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float
    status: str
    error_message: str = ""


class MusicConfig(BaseModel):
    title: str = "Untitled"
    lyrics: str = ""
    caption: str = ""
    genre: str = ""
    sub_style: str = ""
    tempo: str = "120"
    mood: str = ""
    instrumentation: str = ""
    vocal_description: str = ""
    duration: int = 180
    language: str = "English"
    key: str = ""
    time_signature: str = "4/4"
    instrumental: bool = False
    inference_steps: int = 20
    guidance_scale: float = 15.0
    negative_prompt: str = ""
    solver: str = "heun"
    bitrate: str = "320k"
    lora_name: str = ""
    lora_strength: float = 1.0


class LoRAModel(BaseModel):
    name: str
    display_name: str
    trigger_words: str
    strength: float
    size_mb: float
    description: str


class MusicPreset(BaseModel):
    id: str = ""
    name: str = ""
    config: MusicConfig = MusicConfig()
    created_at: str = ""
    updated_at: str = ""


class MusicGeneration(BaseModel):
    id: str = ""
    config: MusicConfig = MusicConfig()
    audio_path: str | None = None
    status: str = "pending"
    created_at: str = ""
    starred: bool = False
    tags: list[str] = []


class ServiceHealthCheck(BaseModel):
    id: str
    name: str
    status: str  # "running" | "stopped" | "error"
    healthy: bool | None = None
    latency_ms: float | None = None
    error: str | None = None


class SystemHealthResponse(BaseModel):
    status: str  # "healthy" | "degraded" | "unhealthy"
    services: list[ServiceHealthCheck]
    timestamp: str


class MusicChatRequest(BaseModel):
    messages: list[dict]
    language: str = "English"
    selected_config: MusicConfig | None = None
