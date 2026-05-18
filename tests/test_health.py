import pytest
from httpx import ASGITransport, AsyncClient

from stack.config import StackConfig
from stack.core.arbiter import Arbiter
from stack.core.registry import Registry
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.main import app
from stack.server.api.system import init_system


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
    init_system(arbiter, supervisor, registry, db, cfg)

    app.state.arbiter = arbiter
    app.state.supervisor = supervisor
    app.state.db = db
    app.state.config = cfg

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c

    await db.close()


async def test_healthz_ok(client):
    resp = await client.get("/healthz")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert "checks" in data
    assert "uptime_seconds" in data
    assert isinstance(data["uptime_seconds"], (int, float))


async def test_healthz_has_service_counts(client):
    resp = await client.get("/healthz")
    data = resp.json()
    assert "services_running" in data
    assert "services_total" in data
