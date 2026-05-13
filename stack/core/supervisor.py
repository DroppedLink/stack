import asyncio
import logging
import os
import signal
import sys
import time
from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from stack.config import BuiltinService, StackConfig
from stack.core.profiles import get_profile
from stack.models import ModelInfo, ModelStatus

if TYPE_CHECKING:
    from stack.database import Database

logger = logging.getLogger(__name__)

BACKOFF_INITIAL = 5.0
BACKOFF_CAP = 60.0


@dataclass
class ProcessInfo:
    model_id: str
    process: asyncio.subprocess.Process
    port: int
    memory_budget: int
    started_at: float = field(default_factory=time.time)
    stdout_buffer: deque = field(default_factory=lambda: deque(maxlen=1000))
    stderr_buffer: deque = field(default_factory=lambda: deque(maxlen=1000))
    requests_served: int = 0
    backoff_delay: float = BACKOFF_INITIAL


class Supervisor:
    def __init__(self, config: StackConfig):
        self.config = config
        self.processes: dict[str, ProcessInfo] = {}
        self._next_port = 8001
        self._monitor_task: asyncio.Task | None = None
        self._db: Database | None = None
        self._stopped_by_user: set[str] = set()

    def set_db(self, db: "Database"):
        self._db = db

    async def reconcile(self):
        """Reset stale running/loading statuses after a restart."""
        if not self._db:
            return
        models = await self._db.list_models()
        reset_count = 0
        for m in models:
            if m.status in (ModelStatus.RUNNING, ModelStatus.LOADING):
                await self._db.update_status(m.id, ModelStatus.AVAILABLE)
                logger.info(
                    "Reconciled stale %s status for model %s",
                    m.status.value, m.id,
                )
                reset_count += 1
        if reset_count:
            logger.info("Reconciled %d stale model(s) to available", reset_count)

    def allocate_port(self) -> int:
        port = self._next_port
        used = {p.port for p in self.processes.values()}
        while port in used:
            port += 1
        self._next_port = port + 1
        return port

    async def start_monitor(self):
        self._monitor_task = asyncio.create_task(self._monitor_loop())

    async def stop_monitor(self):
        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass

    async def _monitor_loop(self):
        while True:
            for model_id, info in list(self.processes.items()):
                if info.process.returncode is not None:
                    await self._handle_crash(model_id, info)
            await asyncio.sleep(2)

    async def _handle_crash(self, model_id: str, info: ProcessInfo):
        exit_code = info.process.returncode
        logger.warning(
            "Model %s exited unexpectedly with code %d",
            model_id, exit_code,
        )

        # Update DB status
        if self._db:
            await self._db.update_status(model_id, ModelStatus.AVAILABLE)

        # Remove from tracked processes
        self.processes.pop(model_id, None)

        # Skip restart if the user explicitly stopped this model
        if model_id in self._stopped_by_user:
            self._stopped_by_user.discard(model_id)
            logger.info("Model %s was stopped by user; not auto-restarting", model_id)
            return

        # Schedule restart with exponential backoff
        delay = info.backoff_delay
        logger.info(
            "Scheduling restart for %s in %.0fs (backoff)", model_id, delay,
        )
        asyncio.create_task(self._restart_with_backoff(model_id, delay))

    async def _restart_with_backoff(self, model_id: str, delay: float):
        await asyncio.sleep(delay)

        # Check again if user stopped while we were waiting
        if model_id in self._stopped_by_user:
            self._stopped_by_user.discard(model_id)
            return

        if not self._db:
            return

        model = await self._db.get_model(model_id)
        if not model:
            logger.warning("Model %s no longer in DB; skipping restart", model_id)
            return

        # Check current DB status - don't restart if already running/being started
        if model.status in (ModelStatus.RUNNING, ModelStatus.LOADING):
            return

        logger.info("Auto-restarting model %s", model_id)
        try:
            info = await self.start_model(model, model.estimated_vram)
            info.backoff_delay = BACKOFF_INITIAL  # reset backoff on success
            endpoint = f"http://localhost:{info.port}"
            await self._db.update_status(model_id, ModelStatus.RUNNING, endpoint)
            logger.info("Model %s auto-restarted on port %d", model_id, info.port)
        except Exception as e:
            logger.error("Auto-restart failed for %s: %s", model_id, e)
            if self._db:
                await self._db.update_status(model_id, ModelStatus.ERROR)
            # Increase backoff for next attempt, capped
            if model_id in self.processes:
                self.processes[model_id].backoff_delay = min(
                    delay * 2, BACKOFF_CAP
                )
            else:
                # Process failed to start, schedule another attempt with increased backoff
                next_delay = min(delay * 2, BACKOFF_CAP)
                logger.info(
                    "Scheduling retry for %s in %.0fs", model_id, next_delay,
                )
                asyncio.create_task(
                    self._restart_with_backoff(model_id, next_delay)
                )

    async def start_model(
        self, model: ModelInfo, mem_budget: int
    ) -> ProcessInfo:
        profile = get_profile(model.backend)
        port = self.allocate_port()
        spec = profile.build_launch_command(model, port, mem_budget, self.config)

        logger.info("Starting %s: %s", model.id, " ".join(spec.command))

        process = await asyncio.create_subprocess_exec(
            *spec.command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        info = ProcessInfo(
            model_id=model.id,
            process=process,
            port=port,
            memory_budget=mem_budget,
        )
        self.processes[model.id] = info

        asyncio.create_task(
            self._read_stream(process.stdout, info.stdout_buffer, model.id)
        )
        asyncio.create_task(
            self._read_stream(process.stderr, info.stderr_buffer, model.id)
        )

        return info

    async def _read_stream(self, stream, buffer, model_id):
        try:
            while True:
                line = await stream.readline()
                if not line:
                    break
                buffer.append(line.decode("utf-8", errors="replace").rstrip())
        except Exception:
            pass

    async def stop_model(self, model_id: str) -> bool:
        info = self.processes.get(model_id)
        if not info:
            return False

        self._stopped_by_user.add(model_id)
        logger.info("Stopping %s (PID %d)", model_id, info.process.pid)

        try:
            info.process.send_signal(signal.SIGTERM)
        except ProcessLookupError:
            pass

        try:
            await asyncio.wait_for(info.process.wait(), timeout=10)
        except asyncio.TimeoutError:
            logger.warning("%s did not exit, sending SIGKILL", model_id)
            try:
                info.process.kill()
            except ProcessLookupError:
                pass
            await info.process.wait()

        del self.processes[model_id]
        return True

    async def stop_all(self):
        for model_id in list(self.processes.keys()):
            await self.stop_model(model_id)

    def get_info(self, model_id: str) -> ProcessInfo | None:
        return self.processes.get(model_id)

    def is_running(self, model_id: str) -> bool:
        info = self.processes.get(model_id)
        return info is not None and info.process.returncode is None

    def get_uptime(self, model_id: str) -> int:
        info = self.processes.get(model_id)
        return int(time.time() - info.started_at) if info else 0

    def get_logs(self, model_id: str, lines: int = 100) -> list[str]:
        info = self.processes.get(model_id)
        if not info:
            return []
        return list(info.stdout_buffer)[-lines:] + list(info.stderr_buffer)[-lines:]

    async def start_service(
        self, service: BuiltinService, mem_budget: int
    ) -> ProcessInfo:
        port = self.allocate_port()
        python = sys.executable
        cmd = [
            python, "-m", service.runner,
            "--port", str(port),
            "--host", "0.0.0.0",
            "--model", service.model_name,
        ]

        logger.info("Starting service %s: %s", service.id, " ".join(cmd))

        env = os.environ.copy()
        if service.env:
            env.update(service.env)

        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )

        info = ProcessInfo(
            model_id=service.id,
            process=process,
            port=port,
            memory_budget=mem_budget,
        )
        self.processes[service.id] = info

        asyncio.create_task(
            self._read_stream(process.stdout, info.stdout_buffer, service.id)
        )
        asyncio.create_task(
            self._read_stream(process.stderr, info.stderr_buffer, service.id)
        )

        return info
