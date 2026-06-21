import pytest
from httpx import ASGITransport, AsyncClient

from stack.config import StackConfig
from stack.core.arbiter import Arbiter
from stack.core.registry import Registry
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.main import app
from stack.models import Backend, ModelInfo, ModelType


@pytest.fixture
async def client(tmp_path):
    cfg = StackConfig()
    cfg.registry.watched_paths = [str(tmp_path / "models")]

    db = Database(str(tmp_path / "test.db"))
    await db.connect()

    arbiter = Arbiter(cfg)
    arbiter._cached_meminfo = {"MemTotal": 128 * (1024**3), "MemAvailable": 100 * (1024**3)}

    supervisor = Supervisor(cfg)
    registry = Registry(cfg, db)

    app.state.arbiter = arbiter
    app.state.supervisor = supervisor
    app.state.registry = registry
    app.state.db = db
    app.state.config = cfg

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c

    await db.close()


async def test_system_status(client):
    resp = await client.get("/api/v1/system/status")
    assert resp.status_code == 200
    data = resp.json()
    assert "memory" in data
    assert "running_models" in data
    assert "capabilities" in data
    assert "hardware" in data
    assert data["memory"]["total_gb"] == 128.0


async def test_list_models_empty(client):
    resp = await client.get("/api/v1/models")
    assert resp.status_code == 200
    assert resp.json() == []


async def test_get_model_not_found(client):
    resp = await client.get("/api/v1/models/nonexistent")
    assert resp.status_code == 404


async def test_start_model_not_found(client):
    resp = await client.post("/api/v1/models/nope/start")
    assert resp.status_code == 404


async def test_evaluate_not_found(client):
    resp = await client.post("/api/v1/evaluate", json={"model_id": "nope"})
    assert resp.status_code == 404


async def test_registry_scan_empty(client):
    resp = await client.post("/api/v1/registry/scan")
    assert resp.status_code == 200
    assert resp.json()["scanned"] == 0


async def test_evaluate_feasible(client):
    await app.state.db.upsert_model(
        ModelInfo(
            id="small-model", name="Small", type=ModelType.LLM,
            path="/tmp/m", backend=Backend.VLLM, estimated_vram=10 * (1024**3),
        )
    )
    resp = await client.post("/api/v1/evaluate", json={"model_id": "small-model"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["feasible"] is True
