from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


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
    model_config = ConfigDict(protected_namespaces=())
    action: str = "start"
    model_id: str


class ConflictInfo(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    model_id: str
    memory_reclaim_gb: float
    priority: int


class AlternativeInfo(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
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
    title: str = Field(default="Untitled", max_length=500, description="Song title")
    lyrics: str = Field(default="", description="Full lyrics with section tags like [Verse], [Chorus]")
    caption: str = Field(default="", description="Rich description of the desired sound")
    genre: str = Field(default="", max_length=100, description="Genre (Pop, Rock, Jazz, etc.)")
    sub_style: str = Field(default="", max_length=200, description="Sub-style or artist reference")
    tempo: str = Field(default="120", description="Tempo in BPM as a string (e.g. '120')")
    mood: str = Field(default="", max_length=100, description="Mood (Upbeat, Melancholic, etc.)")
    instrumentation: str = Field(default="", description="Instrument descriptions")
    vocal_description: str = Field(default="", description="Vocal characteristics")
    duration: int = Field(default=180, ge=5, le=600, description="Duration in seconds (5-600)")
    language: str = Field(default="English", description="Language for vocals")
    key: str = Field(default="", max_length=50, description="Musical key (e.g. C major, A minor)")
    time_signature: str = Field(default="4/4", max_length=10, description="Time signature (4/4, 3/4, 6/8)")
    instrumental: bool = Field(default=False, description="True if no vocals")
    inference_steps: int = Field(default=20, ge=1, le=100, description="Number of inference steps")
    guidance_scale: float = Field(default=15.0, ge=0.0, le=50.0, description="Guidance scale for generation")
    negative_prompt: str = Field(default="", description="What to avoid in generation")
    solver: str = Field(default="heun", description="ODE solver to use")
    bitrate: str = Field(default="320k", description="Output bitrate")
    lora_name: str = Field(default="", max_length=200, description="LoRA adapter name for style transfer")
    lora_strength: float = Field(default=1.0, ge=0.0, le=1.0, description="LoRA strength (0.0-1.0)")
    seed: int | None = Field(default=None, ge=0, description="Random seed for deterministic generation (enables caching)")
    fade_in: float = Field(default=0.0, ge=0.0, le=10.0, description="Fade-in duration in seconds")
    fade_out: float = Field(default=0.0, ge=0.0, le=10.0, description="Fade-out duration in seconds")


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
    scheduled_for: str | None = None


class ServiceHealthCheck(BaseModel):
    id: str
    name: str
    status: str  # "running" | "stopped" | "error"
    healthy: bool | None = None
    latency_ms: float | None = None
    error: str | None = None


class ActivityEntry(BaseModel):
    id: str
    timestamp: str
    type: str
    title: str
    description: str | None
    service_id: str | None
    status: str
    metadata: dict | None


class SystemHealthResponse(BaseModel):
    status: str  # "healthy" | "degraded" | "unhealthy"
    services: list[ServiceHealthCheck]
    timestamp: str


class MusicChatRequest(BaseModel):
    messages: list[dict]
    language: str = "English"
    selected_config: MusicConfig | None = None


# --- Request Models ---


class MusicGenerateRequest(BaseModel):
    """Request body for POST /music/generate.

    Accepts either a top-level MusicConfig as the body or a JSON object
    with a ``config`` key containing the MusicConfig. This preserves the
    existing API contract where both shapes are valid.
    """

    config: MusicConfig = Field(
        default_factory=MusicConfig,
        description="Music generation configuration",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "config": {
                        "title": "Sunset Groove",
                        "caption": "Chill lo-fi hip hop with warm vinyl crackle",
                        "lyrics": "[Verse]\nWalking through the sunset\n",
                        "genre": "Lo-Fi",
                        "tempo": "90",
                        "duration": 180,
                    },
                },
            ],
        },
    }


class MusicPresetCreateRequest(BaseModel):
    """Request body for POST /music/presets."""

    name: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Display name for the preset",
    )
    config: MusicConfig = Field(
        default_factory=MusicConfig,
        description="Music configuration for this preset",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "name": "Chill Lo-Fi Beat",
                    "config": {
                        "genre": "Lo-Fi",
                        "tempo": "85",
                        "mood": "Relaxed",
                        "duration": 180,
                    },
                },
            ],
        },
    }


class MusicPresetUpdateRequest(BaseModel):
    """Request body for PATCH /music/presets/{preset_id}."""

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description="New display name for the preset",
    )
    config: MusicConfig | None = Field(
        default=None,
        description="Updated music configuration",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "name": "Updated Preset Name",
                    "config": {"genre": "Jazz", "tempo": "120"},
                },
            ],
        },
    }


class MusicHistoryUpdateRequest(BaseModel):
    """Request body for PATCH /music/history/{gen_id}."""

    starred: bool | None = Field(
        default=None,
        description="Star/unstar the generation",
    )
    tags: list[str] | None = Field(
        default=None,
        max_length=20,
        description="Tags to assign (max 20 items)",
    )

    @field_validator("tags", mode="before")
    @classmethod
    def _validate_tag_items(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        for tag in v:
            if not isinstance(tag, str):
                raise ValueError(f"Each tag must be a string, got {type(tag).__name__}")
            if len(tag) > 100:
                raise ValueError(f"Tag too long ({len(tag)} chars), max 100: {tag[:50]}")
        return v

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"starred": True, "tags": ["favorite", "chill"]},
            ],
        },
    }


class VoiceHistoryUpdateRequest(BaseModel):
    """Request body for PATCH /voice/history/{gen_id}.

    Used when the client sends JSON (as opposed to Form parameters).
    """

    starred: bool | None = Field(
        default=None,
        description="Star/unstar the generation",
    )
    tags: list[str] | None = Field(
        default=None,
        max_length=20,
        description="Tags to assign (max 20 items)",
    )

    @field_validator("tags", mode="before")
    @classmethod
    def _validate_tag_items(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        for tag in v:
            if not isinstance(tag, str):
                raise ValueError(f"Each tag must be a string, got {type(tag).__name__}")
            if len(tag) > 100:
                raise ValueError(f"Tag too long ({len(tag)} chars), max 100: {tag[:50]}")
        return v

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"starred": True, "tags": ["podcast", "intro"]},
            ],
        },
    }


# --- Image Generation Models ---


class ImageConfig(BaseModel):
    """Configuration for image generation."""

    prompt: str = Field(
        ...,
        description="Text prompt describing the desired image",
    )
    negative_prompt: str = Field(
        default="",
        description="What to avoid in generation",
    )
    width: int = Field(
        default=1024,
        ge=256,
        le=2048,
        description="Image width in pixels (256-2048)",
    )
    height: int = Field(
        default=1024,
        ge=256,
        le=2048,
        description="Image height in pixels (256-2048)",
    )
    num_inference_steps: int = Field(
        default=8,
        ge=1,
        le=100,
        description="Number of inference steps (1-100). Default 8 suits the distilled ERNIE-Image-Turbo.",
    )
    guidance_scale: float = Field(
        default=1.0,
        ge=0.0,
        le=50.0,
        description="Guidance scale (0.0-50.0). Default 1.0 (no CFG) — required by the CFG-distilled ERNIE-Image-Turbo.",
    )
    seed: int | None = Field(
        default=None,
        ge=0,
        description="Random seed for deterministic generation (enables caching)",
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=4,
        description="Number of images to generate (1-4)",
    )
    lora_name: str = Field(
        default="",
        max_length=200,
        description="LoRA adapter name for style transfer",
    )
    lora_strength: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="LoRA strength (0.0-1.0)",
    )
    output_format: str = Field(
        default="png",
        description="Output format (png, jpeg, webp)",
    )
    scheduler: str = Field(
        default="",
        description="Optional scheduler override",
    )
    enhance_prompt: bool = Field(
        default=True,
        description="Expand the prompt with the in-cluster LLM (122B) before generation. Falls back to the raw prompt if unavailable.",
    )


class ImagePreset(BaseModel):
    id: str = ""
    name: str = ""
    config: ImageConfig | None = None
    created_at: str = ""
    updated_at: str = ""


class ImageGeneration(BaseModel):
    id: str = ""
    config: ImageConfig | None = None
    image_paths: list[str] = []
    status: str = "pending"
    created_at: str = ""
    starred: bool = False
    tags: list[str] = []
    generation_time_seconds: float = 0
    scheduled_for: str | None = None


class ImageGenerateRequest(BaseModel):
    """Request body for POST /image/generate.

    Accepts either a top-level ImageConfig as the body or a JSON object
    with a ``config`` key containing the ImageConfig. This preserves the
    existing API contract where both shapes are valid.
    """

    config: ImageConfig = Field(
        ...,
        description="Image generation configuration",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "config": {
                        "prompt": "A serene mountain landscape at sunset",
                        "width": 1024,
                        "height": 768,
                        "num_inference_steps": 28,
                        "guidance_scale": 3.5,
                    },
                },
            ],
        },
    }


class ImagePresetCreateRequest(BaseModel):
    """Request body for POST /image/presets."""

    name: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Display name for the preset",
    )
    config: ImageConfig = Field(
        default_factory=ImageConfig,
        description="Image configuration for this preset",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "name": "Landscape Wide",
                    "config": {
                        "prompt": "A scenic landscape",
                        "width": 1024,
                        "height": 768,
                        "guidance_scale": 3.5,
                    },
                },
            ],
        },
    }


class ImagePresetUpdateRequest(BaseModel):
    """Request body for PATCH /image/presets/{preset_id}."""

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description="New display name for the preset",
    )
    config: ImageConfig | None = Field(
        default=None,
        description="Updated image configuration",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "name": "Updated Preset Name",
                    "config": {"width": 768, "height": 1024},
                },
            ],
        },
    }


class ImageHistoryUpdateRequest(BaseModel):
    """Request body for PATCH /image/history/{gen_id}."""

    starred: bool | None = Field(
        default=None,
        description="Star/unstar the generation",
    )
    tags: list[str] | None = Field(
        default=None,
        max_length=20,
        description="Tags to assign (max 20 items)",
    )

    @field_validator("tags", mode="before")
    @classmethod
    def _validate_tag_items(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        for tag in v:
            if not isinstance(tag, str):
                raise ValueError(f"Each tag must be a string, got {type(tag).__name__}")
            if len(tag) > 100:
                raise ValueError(f"Tag too long ({len(tag)} chars), max 100: {tag[:50]}")
        return v

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"starred": True, "tags": ["landscape", "sunset"]},
            ],
        },
    }

class TemplateCreate(BaseModel):
    """Request body for POST /templates."""
    name: str = Field(..., min_length=1, max_length=200, description='Template name')
    category: str = Field(..., pattern='^(chat|music|voice)$', description='Category')
    description: str = Field(default='', max_length=500, description='Description')
    config: str = Field(..., description='JSON config blob')


class TemplateUpdate(BaseModel):
    """Request body for PATCH /templates/{id}."""
    name: str | None = Field(default=None, min_length=1, max_length=200)
    category: str | None = Field(default=None, pattern='^(chat|music|voice)$')
    description: str | None = Field(default=None, max_length=500)
    config: str | None = None


class TemplateResponse(BaseModel):
    id: str
    name: str
    category: str
    description: str
    config: str
    created_at: str
    updated_at: str
    usage_count: int
    pinned: bool


# --- Config Management ---


class ConfigMemoryResponse(BaseModel):
    system_reserved_gb: float
    stack_overhead_gb: float
    scan_interval_s: float


class ConfigRegistryResponse(BaseModel):
    watched_paths: list[str]
    scan_interval_s: float


class ConfigServiceResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    id: str
    name: str
    type: str
    backend: str
    runner: str
    model_name: str
    estimated_vram_gb: float
    priority: int
    capabilities: list[str]
    note: str
    env: dict[str, str] | None
    port: int


class ConfigResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    """Full config response returned by GET /system/config."""
    server: dict
    memory: ConfigMemoryResponse
    registry: ConfigRegistryResponse
    model_defaults: dict
    model_overrides: dict
    builtin_services: list[ConfigServiceResponse]
    api_keys: list[str]


class ConfigUpdateRequest(BaseModel):
    """Allowed fields for PATCH /system/config.

    Only safe, non-destructive fields can be updated. Server host/port and
    api_keys are intentionally excluded from updates via this endpoint.
    """
    memory: ConfigMemoryResponse | None = None
    registry: ConfigRegistryResponse | None = None
    builtin_services: list[ConfigServiceResponse] | None = None


class HealthzCheck(BaseModel):
    name: str
    healthy: bool
    detail: str = ""


class HealthzResponse(BaseModel):
    status: str  # "ok" or "degraded"
    uptime_seconds: float
    checks: list[HealthzCheck]
    services_running: int
    services_total: int

