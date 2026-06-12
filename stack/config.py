import dataclasses
import os
import tempfile
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import List

import yaml


# Fields whose values should be masked when serializing for API responses
_SECRET_PATTERNS = ("api_key", "secret", "password", "token")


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
    cors_origins: list[str] = field(default_factory=lambda: [
        "http://localhost:5173",
        "http://localhost:8080",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:8080",
    ])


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
    port: int = 0  # fixed port for the runner; 0 = auto-allocate
    startup_timeout_s: float = 60.0  # seconds to wait for health check before giving up


@dataclass
class StackConfig:
    server: ServerConfig = field(default_factory=ServerConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    registry: RegistryConfig = field(default_factory=RegistryConfig)
    model_defaults: ModelDefaults = field(default_factory=ModelDefaults)
    model_overrides: dict[str, ModelOverride] = field(default_factory=dict)
    builtin_services: list[BuiltinService] = field(default_factory=list)
    api_keys: list[str] = field(default_factory=list)


def _mask_value(key: str, value: object) -> object:
    """Mask values for keys that look like secrets."""
    key_lower = key.lower()
    if any(p in key_lower for p in _SECRET_PATTERNS):
        if isinstance(value, str) and value:
            return value[:3] + "****"
        if isinstance(value, list):
            return [v[:3] + "****" if isinstance(v, str) and v else "****" for v in value]
    return value


def _dataclass_to_dict(obj: object, mask_secrets: bool = True) -> object:
    """Recursively convert a dataclass to a dict, optionally masking secrets."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        result = {}
        for f in dataclasses.fields(obj):
            val = getattr(obj, f.name)
            result[f.name] = _dataclass_to_dict(val, mask_secrets) if dataclasses.is_dataclass(val) and not isinstance(val, type) else (
                [_dataclass_to_dict(v, mask_secrets) for v in val] if isinstance(val, list) else (
                    {k: _dataclass_to_dict(v, mask_secrets) for k, v in val.items()} if isinstance(val, dict) else (
                        _mask_value(f.name, val) if mask_secrets else val
                    )
                )
            )
        return result
    return obj


def config_to_dict(cfg: StackConfig, mask_secrets: bool = True) -> dict:
    """Serialize a StackConfig to a plain dict.

    When *mask_secrets* is True (the default), values for keys containing
    api_key/secret/password/token are obfuscated so they are safe to return
    in API responses.
    """
    return _dataclass_to_dict(cfg, mask_secrets=mask_secrets)


def save_config(cfg: StackConfig, path: str | Path = "config.yaml") -> None:
    """Write *cfg* to *path* as YAML using an atomic write (write-to-temp then rename).

    This avoids leaving a partially-written config file if the process is
    interrupted mid-write.
    """
    path = Path(path)

    # Build the raw dict matching config.yaml structure
    raw: dict = {
        "server": asdict(cfg.server),
        "memory": asdict(cfg.memory),
        "registry": asdict(cfg.registry),
        "models": {
            "defaults": asdict(cfg.model_defaults),
            "overrides": {name: asdict(ovr) for name, ovr in cfg.model_overrides.items()},
        },
        "services": [asdict(svc) for svc in cfg.builtin_services],
    }
    if cfg.api_keys:
        raw["api_keys"] = cfg.api_keys

    # Atomic write: write to temp file in same dir, then rename
    dir_path = path.parent
    dir_path.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=str(dir_path), suffix=".yaml.tmp")
    try:
        with os.fdopen(fd, "w") as f:
            yaml.dump(raw, f, default_flow_style=False, sort_keys=False)
        os.replace(tmp_path, str(path))
    except BaseException:
        # Clean up temp file on error
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def load_config(path: str | Path = "config.yaml") -> StackConfig:
    path = Path(path)

    # If path doesn't exist, try resolving relative to the project root
    # (handles case where server starts from web/ subdirectory)
    if not path.exists():
        # Try parent of current directory (if we're in web/, look in ../)
        current_dir = Path.cwd()
        parent_config = current_dir.parent / path
        if parent_config.exists():
            path = parent_config
        else:
            # Try resolving relative to this file's directory (stack/)
            this_file_dir = Path(__file__).parent
            root_config = this_file_dir / path
            if root_config.exists():
                path = root_config

    # API keys from env var are always available, even without a config file
    api_keys_env = os.environ.get("STACK_API_KEYS")
    if api_keys_env:
        api_keys = [k.strip() for k in api_keys_env.split(",") if k.strip()]
    else:
        api_keys = None  # sentinel: will be filled from YAML or default to []

    if not path.exists():
        return StackConfig(api_keys=api_keys if api_keys is not None else [])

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

    # API keys: env var takes precedence over config file
    if api_keys is None:
        api_keys = raw.get("api_keys", [])

    return StackConfig(
        server=server,
        memory=memory,
        registry=registry,
        model_defaults=defaults,
        model_overrides=overrides,
        builtin_services=services,
        api_keys=api_keys,
    )
