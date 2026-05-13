import pytest

from stack.database import Database
from stack.models import Backend, ModelInfo, ModelStatus, ModelType


@pytest.fixture
async def db(tmp_path):
    database = Database(str(tmp_path / "test.db"))
    await database.connect()
    yield database
    await database.close()


async def test_upsert_and_get(db):
    model = ModelInfo(
        id="test-model",
        name="Test Model",
        type=ModelType.LLM,
        path="/tmp/test-model",
        backend=Backend.VLLM,
        size_disk=1000,
        estimated_vram=1300,
        capabilities=["chat"],
    )
    await db.upsert_model(model)
    result = await db.get_model("test-model")
    assert result is not None
    assert result.id == "test-model"
    assert result.name == "Test Model"
    assert result.type == ModelType.LLM
    assert result.backend == Backend.VLLM
    assert result.capabilities == ["chat"]


async def test_list_models(db):
    for i in range(3):
        await db.upsert_model(
            ModelInfo(
                id=f"model-{i}",
                name=f"Model {i}",
                type=ModelType.LLM,
                path=f"/tmp/model-{i}",
                backend=Backend.VLLM,
            )
        )
    models = await db.list_models()
    assert len(models) == 3


async def test_update_status(db):
    await db.upsert_model(
        ModelInfo(
            id="m1", name="M1", type=ModelType.LLM,
            path="/tmp/m1", backend=Backend.VLLM,
        )
    )
    await db.update_status("m1", ModelStatus.RUNNING, "http://localhost:8001")
    result = await db.get_model("m1")
    assert result.status == ModelStatus.RUNNING
    assert result.endpoint == "http://localhost:8001"


async def test_delete_model(db):
    await db.upsert_model(
        ModelInfo(
            id="m1", name="M1", type=ModelType.LLM,
            path="/tmp/m1", backend=Backend.VLLM,
        )
    )
    await db.delete_model("m1")
    result = await db.get_model("m1")
    assert result is None


async def test_upsert_replaces(db):
    await db.upsert_model(
        ModelInfo(
            id="m1", name="Old Name", type=ModelType.LLM,
            path="/tmp/m1", backend=Backend.VLLM,
        )
    )
    await db.upsert_model(
        ModelInfo(
            id="m1", name="New Name", type=ModelType.IMAGE_GEN,
            path="/tmp/m1", backend=Backend.DIFFUSERS,
        )
    )
    result = await db.get_model("m1")
    assert result.name == "New Name"
    assert result.type == ModelType.IMAGE_GEN
