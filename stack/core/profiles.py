from abc import ABC, abstractmethod
from dataclasses import dataclass

from stack.config import StackConfig
from stack.models import Backend, ModelInfo

GB = 1024**3


@dataclass
class LaunchSpec:
    command: list[str]
    port: int
    ready_pattern: str
    health_url: str | None = None


class ModelProfile(ABC):
    @abstractmethod
    def build_launch_command(
        self,
        model: ModelInfo,
        port: int,
        mem_budget_bytes: int,
        config: StackConfig,
    ) -> LaunchSpec: ...

    @abstractmethod
    def estimate_memory(self, model: ModelInfo) -> int: ...


class VLLMProfile(ModelProfile):
    def build_launch_command(
        self,
        model: ModelInfo,
        port: int,
        mem_budget_bytes: int,
        config: StackConfig,
    ) -> LaunchSpec:
        total = _get_total_memory()
        utilization = min(mem_budget_bytes / total, 0.95) if total > 0 else 0.9
        max_len = 4096
        override = config.model_overrides.get(model.id)
        if override and override.max_context:
            max_len = override.max_context

        cmd = [
            "python", "-m", "vllm.entrypoints.openai.api_server",
            "--model", model.path,
            "--gpu-memory-utilization", f"{utilization:.3f}",
            "--max-model-len", str(max_len),
            "--dtype", "auto",
            "--port", str(port),
        ]
        return LaunchSpec(
            command=cmd,
            port=port,
            ready_pattern="Uvicorn running on",
            health_url=f"http://localhost:{port}/health",
        )

    def estimate_memory(self, model: ModelInfo) -> int:
        if model.size_disk > 0:
            return int(model.size_disk * 1.3)
        return 0


class LlamaCppProfile(ModelProfile):
    def build_launch_command(
        self,
        model: ModelInfo,
        port: int,
        mem_budget_bytes: int,
        config: StackConfig,
    ) -> LaunchSpec:
        ctx_size = 4096
        override = config.model_overrides.get(model.id)
        if override and override.max_context:
            ctx_size = override.max_context

        cmd = [
            "llama-server",
            "--model", model.path,
            "--ctx-size", str(ctx_size),
            "--port", str(port),
            "--host", "0.0.0.0",
        ]
        return LaunchSpec(
            command=cmd,
            port=port,
            ready_pattern="llama server listening",
            health_url=f"http://localhost:{port}/health",
        )

    def estimate_memory(self, model: ModelInfo) -> int:
        if model.size_disk > 0:
            return int(model.size_disk * 1.15)
        return 0


class DiffusersProfile(ModelProfile):
    def build_launch_command(
        self,
        model: ModelInfo,
        port: int,
        mem_budget_bytes: int,
        config: StackConfig,
    ) -> LaunchSpec:
        cmd = [
            "python", "-m", "stack.runners.diffusers_server",
            "--model-path", model.path,
            "--port", str(port),
            "--host", "0.0.0.0",
        ]
        return LaunchSpec(
            command=cmd,
            port=port,
            ready_pattern="Diffusion server ready",
            health_url=f"http://localhost:{port}/health",
        )

    def estimate_memory(self, model: ModelInfo) -> int:
        if model.size_disk > 0:
            return int(model.size_disk * 1.1)
        return 0


class WhisperProfile(ModelProfile):
    def build_launch_command(
        self,
        model: ModelInfo,
        port: int,
        mem_budget_bytes: int,
        config: StackConfig,
    ) -> LaunchSpec:
        cmd = [
            "python", "-m", "stack.runners.whisper_server",
            "--model-path", model.path,
            "--port", str(port),
            "--host", "0.0.0.0",
        ]
        return LaunchSpec(
            command=cmd,
            port=port,
            ready_pattern="Whisper server ready",
            health_url=f"http://localhost:{port}/health",
        )

    def estimate_memory(self, model: ModelInfo) -> int:
        if model.size_disk > 0:
            return int(model.size_disk * 1.1)
        return 0



class ACEStepProfile(ModelProfile):
    def build_launch_command(
        self,
        model: ModelInfo,
        port: int,
        mem_budget_bytes: int,
        config: StackConfig,
    ) -> LaunchSpec:
        cmd = [
            "python", "-m", "stack.runners.acestep_server",
            "--port", str(port),
            "--host", "0.0.0.0",
        ]
        return LaunchSpec(
            command=cmd,
            port=port,
            ready_pattern="ACE-Step server ready",
            health_url=f"http://localhost:{port}/health",
        )

    def estimate_memory(self, model: ModelInfo) -> int:
        if model.size_disk > 0:
            return int(model.size_disk * 1.2)
        return 8 * GB

_PROFILES: dict[Backend, ModelProfile] = {
    Backend.VLLM: VLLMProfile(),
    Backend.LLAMACPP: LlamaCppProfile(),
    Backend.DIFFUSERS: DiffusersProfile(),
    Backend.WHISPER: WhisperProfile(),
    Backend.ACESTEP: ACEStepProfile(),
}


def get_profile(backend: Backend) -> ModelProfile:
    return _PROFILES.get(backend, VLLMProfile())


def _get_total_memory() -> int:
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) * 1024
    except FileNotFoundError:
        pass
    return 128 * GB
