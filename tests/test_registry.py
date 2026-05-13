import json

import pytest

from stack.config import StackConfig
from stack.core.registry import Registry
from stack.database import Database
from stack.models import ModelType, Backend


@pytest.fixture
async def registry(tmp_path):
    cfg = StackConfig()
    cfg.registry.watched_paths = [str(tmp_path / "models")]
    db = Database(str(tmp_path / "test.db"))
    await db.connect()
    reg = Registry(cfg, db)
    yield reg, db
    await db.close()


async def test_scan_empty_dir(registry):
    reg, db = registry
    (reg.config.registry.watched_paths[0].rstrip("/") and
     __import__("pathlib").Path(reg.config.registry.watched_paths[0]).mkdir(
         parents=True, exist_ok=True
     ))
    discovered = await reg.scan_all()
    assert discovered == []


async def test_scan_gguf(registry, tmp_path):
    reg, db = registry
    model_dir = tmp_path / "models"
    model_dir.mkdir()
    gguf_file = model_dir / "qwen3-32b-q4_k.gguf"
    # Write a minimal GGUF-like file (won't parse header but will detect by extension)
    gguf_file.write_bytes(b"GGUF" + b"\x00" * 100)

    discovered = await reg.scan_all()
    assert len(discovered) == 1
    assert discovered[0].type == ModelType.LLM
    assert discovered[0].backend == Backend.LLAMACPP
    assert discovered[0].size_disk == 104  # 4 + 100


async def test_scan_hf_model(registry, tmp_path):
    reg, db = registry
    model_dir = tmp_path / "models" / "my-llm"
    model_dir.mkdir(parents=True)

    config = {
        "model_type": "llama",
        "num_hidden_layers": 32,
        "hidden_size": 4096,
    }
    (model_dir / "config.json").write_text(json.dumps(config))
    (model_dir / "model-00001.safetensors").write_bytes(b"x" * 1000)

    discovered = await reg.scan_all()
    assert len(discovered) == 1
    assert discovered[0].type == ModelType.LLM
    assert discovered[0].backend == Backend.VLLM
    assert discovered[0].parameters == "6B"


async def test_scan_diffusion_model(registry, tmp_path):
    reg, db = registry
    model_dir = tmp_path / "models" / "flux-dev"
    model_dir.mkdir(parents=True)

    (model_dir / "model_index.json").write_text(
        json.dumps({"_class_name": "FluxPipeline"})
    )
    (model_dir / "transformer" / "model.safetensors").parent.mkdir()
    (model_dir / "transformer" / "model.safetensors").write_bytes(b"x" * 2000)

    discovered = await reg.scan_all()
    assert len(discovered) == 1
    assert discovered[0].type == ModelType.IMAGE_GEN
    assert discovered[0].backend == Backend.DIFFUSERS


async def test_scan_voice_model(registry, tmp_path):
    reg, db = registry
    model_dir = tmp_path / "models" / "whisper-large"
    model_dir.mkdir(parents=True)
    (model_dir / "model.pt").write_bytes(b"x" * 3000)

    discovered = await reg.scan_all()
    assert len(discovered) == 1
    assert discovered[0].type == ModelType.VOICE
    assert discovered[0].backend == Backend.WHISPER
    assert "speech_to_text" in discovered[0].capabilities


async def test_scan_tts_model(registry, tmp_path):
    reg, db = registry
    model_dir = tmp_path / "models" / "tts-small"
    model_dir.mkdir(parents=True)
    (model_dir / "model.bin").write_bytes(b"x" * 500)

    discovered = await reg.scan_all()
    assert len(discovered) == 1
    assert "text_to_speech" in discovered[0].capabilities


async def test_scan_multimodal_model(registry, tmp_path):
    reg, db = registry
    model_dir = tmp_path / "models" / "qwen-vl"
    model_dir.mkdir(parents=True)

    config = {
        "model_type": "qwen2_vl",
        "num_hidden_layers": 28,
        "hidden_size": 3584,
        "vision_config": {"hidden_size": 1024},
    }
    (model_dir / "config.json").write_text(json.dumps(config))
    (model_dir / "model-00001.safetensors").write_bytes(b"x" * 1000)

    discovered = await reg.scan_all()
    assert len(discovered) == 1
    assert discovered[0].type == ModelType.MULTIMODAL
    assert "vision" in discovered[0].capabilities


async def test_make_id():
    reg = Registry(StackConfig(), None)
    assert reg._make_id("Qwen3-32B") == "qwen3-32b"
    assert reg._make_id("flux_dev", "fp16") == "flux-dev-fp16"


async def test_estimate_params():
    reg = Registry(StackConfig(), None)
    assert reg._estimate_params({
        "num_hidden_layers": 32, "hidden_size": 4096
    }) == "6B"
    assert reg._estimate_params({
        "num_hidden_layers": 12, "hidden_size": 768
    }) == "85M"
    assert reg._estimate_params({}) == ""
