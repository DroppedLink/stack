from dataclasses import dataclass, field
from pathlib import Path
from typing import List

import yaml


@dataclass
class MemoryConfig:
    system_reserved_gb: float = 8.0
    stack_overhead_gb: float = 2.0
    scan_interval_s: float = 2.0


@dataclass
class RegistryConfig:
    watched_paths: List[str] = field(default_factory=lambda: [
        "/home/swhite/models/llm",
        "/home/swhite/models/image",
        "/home/swhite/models/voice",
        "/home/swhite/models/multimodal",
    ])
    scan_interval_s: float = 60.0


@dataclass
class ServerConfig:
    host: str = "0.0.0.0"
    port: int = 8080


@dataclass
class ModelDefaults:
    backend: str = "vllm"
    priority: int = 5


@dataclass
class ModelOverride:
    backend: str | None = None
    priority: int | None = None
    max_context: int | None = None


@dataclass
class BuiltinService:
    id: str
    name: str
    type: str  # "stt" or "tts"
    backend: str
    runner: str  # python module path, e.g. "stack.runners.whisper_server"
    model_name: str  # model to load, e.g. "large-v3"
    estimated_vram_gb: float
    priority: int = 5
    capabilities: list[str] = field(default_factory=list)
    note: str = ""
    env: dict[str, str] | None = None


@dataclass
class StackConfig:
    server: ServerConfig = field(default_factory=ServerConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    registry: RegistryConfig = field(default_factory=RegistryConfig)
    model_defaults: ModelDefaults = field(default_factory=ModelDefaults)
    model_overrides: dict[str, ModelOverride] = field(default_factory=dict)
    builtin_services: list[BuiltinService] = field(default_factory=list)
    api_keys: list[str] = field(default_factory=list)


def load_config(path: str | Path = "config.yaml") -> StackConfig:
    path = Path(path)
    if not path.exists():
        return StackConfig()

    with open(path) as f:
        raw = yaml.safe_load(f) or {}

    server = ServerConfig(**raw.get("server", {}))
    memory = MemoryConfig(**raw.get("memory", {}))
    registry = RegistryConfig(**raw.get("registry", {}))

    models_raw = raw.get("models", {})
    defaults = ModelDefaults(**models_raw.get("defaults", {}))
    overrides = {}
    for name, ovr in models_raw.get("overrides", {}).items():
        overrides[name] = ModelOverride(**ovr)

    services = [
        BuiltinService(**svc) for svc in raw.get("services", [])
    ]

    return StackConfig(
        server=server,
        memory=memory,
        registry=registry,
        model_defaults=defaults,
        model_overrides=overrides,
        builtin_services=services,
        api_keys=raw.get("api_keys", []),
    )
