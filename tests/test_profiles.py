from stack.config import StackConfig
from stack.core.profiles import get_profile, VLLMProfile, LlamaCppProfile
from stack.models import Backend, ModelInfo, ModelType

GB = 1024**3


def test_vllm_builds_command():
    cfg = StackConfig()
    profile = get_profile(Backend.VLLM)
    model = ModelInfo(
        id="test-llm", name="Test LLM", type=ModelType.LLM,
        path="/tmp/model", backend=Backend.VLLM,
    )
    spec = profile.build_launch_command(model, 8001, 50 * GB, cfg)
    assert "--model" in spec.command
    assert "/tmp/model" in spec.command
    assert "--port" in spec.command
    assert "8001" in spec.command
    assert "--gpu-memory-utilization" in spec.command
    assert spec.health_url == "http://localhost:8001/health"


def test_llamacpp_builds_command():
    cfg = StackConfig()
    profile = get_profile(Backend.LLAMACPP)
    model = ModelInfo(
        id="test-gguf", name="Test GGUF", type=ModelType.LLM,
        path="/tmp/model.gguf", backend=Backend.LLAMACPP,
    )
    spec = profile.build_launch_command(model, 8002, 30 * GB, cfg)
    assert "llama-server" in spec.command
    assert "/tmp/model.gguf" in spec.command
    assert "8002" in spec.command


def test_vllm_memory_estimate():
    profile = VLLMProfile()
    model = ModelInfo(
        id="m1", name="M1", type=ModelType.LLM,
        path="/tmp/m1", backend=Backend.VLLM, size_disk=20 * GB,
    )
    assert profile.estimate_memory(model) == int(20 * GB * 1.3)


def test_llamacpp_memory_estimate():
    profile = LlamaCppProfile()
    model = ModelInfo(
        id="m1", name="M1", type=ModelType.LLM,
        path="/tmp/m1.gguf", backend=Backend.LLAMACPP, size_disk=20 * GB,
    )
    assert profile.estimate_memory(model) == int(20 * GB * 1.15)


def test_vllm_with_override():
    cfg = StackConfig()
    cfg.model_overrides["my-model"] = type(
        "Override", (), {"backend": "vllm", "priority": 1, "max_context": 8192}
    )()
    profile = VLLMProfile()
    model = ModelInfo(
        id="my-model", name="My Model", type=ModelType.LLM,
        path="/tmp/my-model", backend=Backend.VLLM,
    )
    spec = profile.build_launch_command(model, 8001, 50 * GB, cfg)
    assert "8192" in spec.command
