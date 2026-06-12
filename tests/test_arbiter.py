import pytest
from stack.config import StackConfig
from stack.core.arbiter import Arbiter
from stack.models import Backend, ModelInfo, ModelType

GB = 1024**3


def test_usable_pool():
    cfg = StackConfig()
    arbiter = Arbiter(cfg)
    # 128 GB total - 8 reserved - 2 overhead = 118 GB
    arbiter._cached_meminfo = {"MemTotal": 128 * GB, "MemAvailable": 100 * GB}
    assert arbiter.usable_pool == 118 * GB


@pytest.mark.asyncio
async def test_can_fit_when_empty():
    cfg = StackConfig()
    arbiter = Arbiter(cfg)
    arbiter._cached_meminfo = {"MemTotal": 128 * GB, "MemAvailable": 100 * GB}
    assert await arbiter.can_fit(50 * GB)
    assert not await arbiter.can_fit(200 * GB)


@pytest.mark.asyncio
async def test_reserve_reduces_free():
    cfg = StackConfig()
    arbiter = Arbiter(cfg)
    arbiter._cached_meminfo = {"MemTotal": 128 * GB, "MemAvailable": 100 * GB}
    await arbiter.reserve("m1", 20 * GB, 5)
    assert arbiter.free_for_models == 98 * GB


@pytest.mark.asyncio
async def test_release_restores_free():
    cfg = StackConfig()
    arbiter = Arbiter(cfg)
    arbiter._cached_meminfo = {"MemTotal": 128 * GB, "MemAvailable": 100 * GB}
    await arbiter.reserve("m1", 20 * GB, 5)
    await arbiter.release("m1")
    assert arbiter.free_for_models == 118 * GB


def test_evaluate_feasible():
    cfg = StackConfig()
    arbiter = Arbiter(cfg)
    arbiter._cached_meminfo = {"MemTotal": 128 * GB, "MemAvailable": 100 * GB}

    model = ModelInfo(
        id="small-model", name="Small", type=ModelType.LLM,
        path="/tmp/m", backend=Backend.VLLM, estimated_vram=10 * GB,
    )
    result = arbiter.evaluate(model, [])
    assert result["feasible"] is True
    assert result["required_memory_gb"] == 10.0
    assert result["available_memory_gb"] == 118.0


@pytest.mark.asyncio
async def test_evaluate_not_feasible_with_conflicts():
    cfg = StackConfig()
    arbiter = Arbiter(cfg)
    arbiter._cached_meminfo = {"MemTotal": 128 * GB, "MemAvailable": 100 * GB}
    await arbiter.reserve("big-llm", 100 * GB, 5)

    model = ModelInfo(
        id="image-model", name="Image", type=ModelType.IMAGE_GEN,
        path="/tmp/m", backend=Backend.DIFFUSERS, estimated_vram=30 * GB,
    )
    result = arbiter.evaluate(model, [])
    assert result["feasible"] is False
    assert len(result["conflicts"]) > 0
    assert result["conflicts"][0].model_id == "big-llm"


@pytest.mark.asyncio
async def test_evaluate_alternatives():
    cfg = StackConfig()
    arbiter = Arbiter(cfg)
    arbiter._cached_meminfo = {"MemTotal": 128 * GB, "MemAvailable": 100 * GB}
    await arbiter.reserve("big-llm", 100 * GB, 5)

    requested = ModelInfo(
        id="flux-dev-fp16", name="Flux Dev FP16", type=ModelType.IMAGE_GEN,
        path="/tmp/flux", backend=Backend.DIFFUSERS, estimated_vram=24 * GB,
    )
    alt = ModelInfo(
        id="flux-dev-fp8", name="Flux Dev FP8", type=ModelType.IMAGE_GEN,
        path="/tmp/flux8", backend=Backend.DIFFUSERS, estimated_vram=12 * GB,
    )
    result = arbiter.evaluate(requested, [requested, alt])
    assert len(result["alternatives"]) == 1
    assert result["alternatives"][0]["model_id"] == "flux-dev-fp8"


@pytest.mark.asyncio
async def test_memory_state():
    cfg = StackConfig()
    arbiter = Arbiter(cfg)
    arbiter._cached_meminfo = {"MemTotal": 128 * GB, "MemAvailable": 100 * GB}
    await arbiter.reserve("m1", 20 * GB, 5)

    state = arbiter.get_memory_state()
    assert state.total_gb == 128.0
    assert state.used_by_models_gb == 20.0
    assert state.system_reserved_gb == 10.0
    assert state.usable_pool_gb == 118.0
