"""Service auto-start helper.

When an endpoint needs a service that isn't running, this module can
transparently start it and wait for it to become healthy before proceeding
with the original request.
"""

import asyncio
import logging
import time

import httpx

from stack.config import BuiltinService, StackConfig
from stack.core.arbiter import Arbiter
from stack.core.supervisor import Supervisor
from stack.database import Database
from stack.models import ModelInfo, ModelStatus
from stack.server.api.services import _get_builtin_service

logger = logging.getLogger("stack.autostart")

DEFAULT_TIMEOUT = 120  # seconds


async def ensure_service_running(
    service_id: str,
    supervisor: Supervisor,
    db: Database,
    config: StackConfig,
    arbiter: Arbiter | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> tuple[bool, bool, str | None]:
    """Ensure a service is running, auto-starting if needed.

    Returns:
        (success, was_already_running, error_message)

    If the service is already running or in LOADING state, this waits for it
    to become healthy and returns was_already_running=True.

    If the service needs to be started, it starts it and waits for the health
    endpoint to respond.  Returns was_already_running=False in that case.

    On failure, returns (False, False, error_message).
    """
    # Check if already running in the supervisor
    info = supervisor.get_info(service_id)
    if info is not None and info.process.returncode is None:
        # Already running — verify health
        healthy = await _wait_for_health(info.port, timeout=min(timeout, 10))
        if healthy:
            return True, True, None
        # Process is alive but unhealthy; fall through and try a fresh wait
        logger.warning(
            "Service %s is running (port %d) but not healthy; waiting longer",
            service_id, info.port,
        )
        healthy = await _wait_for_health(info.port, timeout=timeout)
        if healthy:
            return True, True, None
        return False, True, f"Service {service_id} is running but unhealthy"

    # Check if the model exists in the database
    model = await db.get_model(service_id)
    if not model:
        return False, False, f"Service '{service_id}' is not registered"

    # If LOADING, another start is in progress — just wait for it
    if model.status == ModelStatus.LOADING:
        logger.info("Service %s is LOADING; waiting for it to become healthy", service_id)
        # Poll until status changes from LOADING
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            await asyncio.sleep(2)
            model = await db.get_model(service_id)
            if not model:
                return False, False, f"Service '{service_id}' disappeared during loading"
            if model.status == ModelStatus.RUNNING:
                info = supervisor.get_info(service_id)
                if info:
                    healthy = await _wait_for_health(info.port, timeout=min(15, deadline - time.monotonic()))
                    if healthy:
                        return True, True, None
            if model.status == ModelStatus.ERROR:
                return False, False, f"Service '{service_id}' failed to start"
            if model.status == ModelStatus.AVAILABLE:
                # It went back to available (crashed during load?) — start it ourselves
                break
        else:
            return False, False, f"Service '{service_id}' did not become healthy within {timeout}s"

    # Need to start it
    svc = _get_builtin_service(service_id)
    if not svc:
        return False, False, f"No builtin service config for '{service_id}'"

    # Check memory budget via arbiter if available
    if arbiter and not await arbiter.can_fit(model.estimated_vram):
        free_gb = arbiter.free_for_models / (1024**3)
        needed_gb = model.estimated_vram / (1024**3)
        return False, False, (
            f"Not enough memory to auto-start {service_id}. "
            f"Need {needed_gb:.1f} GB, have {free_gb:.1f} GB free."
        )

    # Reserve memory and start
    if arbiter:
        await arbiter.reserve(service_id, model.estimated_vram, model.priority)
    await db.update_status(service_id, ModelStatus.LOADING)

    try:
        info = await supervisor.start_service(svc, model.estimated_vram)
        port = info.port

        # Wait for the service to become healthy
        healthy = await _wait_for_health(port, timeout=timeout)
        if not healthy:
            # Clean up
            await supervisor.stop_model(service_id)
            if arbiter:
                await arbiter.release(service_id)
            await db.update_status(service_id, ModelStatus.ERROR)
            return False, False, f"Service '{service_id}' failed to become healthy within {timeout}s"

        endpoint = f"http://localhost:{port}"
        await db.update_status(service_id, ModelStatus.RUNNING, endpoint)
        logger.info("Auto-started service %s on port %d", service_id, port)
        return True, False, None

    except Exception as e:
        logger.error("Auto-start failed for %s: %s", service_id, e)
        if arbiter:
            await arbiter.release(service_id)
        await db.update_status(service_id, ModelStatus.ERROR)
        return False, False, f"Failed to auto-start '{service_id}': {e}"


async def _wait_for_health(port: int, timeout: float = 30) -> bool:
    """Poll a service's /health endpoint until it responds or times out."""
    deadline = time.monotonic() + timeout
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(5.0, connect=3.0),
    ) as client:
        while time.monotonic() < deadline:
            for host in ("127.0.0.1", "localhost"):
                try:
                    resp = await client.get(f"http://{host}:{port}/health")
                    if resp.status_code < 500:
                        return True
                except (httpx.ConnectError, httpx.TimeoutException):
                    pass
            remaining = deadline - time.monotonic()
            if remaining > 2:
                await asyncio.sleep(2)
            elif remaining > 0:
                await asyncio.sleep(remaining)
        return False
