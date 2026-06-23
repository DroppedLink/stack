import asyncio
import json
import logging
import os
import signal
import sys
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from stack.config import BuiltinService, StackConfig
from stack.core.profiles import get_profile
from stack.models import ModelInfo, ModelStatus

if TYPE_CHECKING:
    from stack.database import Database

logger = logging.getLogger(__name__)

BACKOFF_INITIAL = 5.0
BACKOFF_CAP = 60.0
_MAX_BUFFER_BYTES = 1_000_000


def _is_stack_runner(pid: int) -> bool:
    """Check whether a PID looks like a Stack-managed runner subprocess."""
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_text().replace("\0", " ")
        return "stack.runners" in cmdline or "stack/runners" in cmdline
    except (FileNotFoundError, PermissionError):
        return False

STATE_FILE = Path("stack.state.json")


class AdoptedProcess:
    """Wraps a PID adopted from a previous session for liveness tracking."""

    def __init__(self, pid: int):
        self._pid = pid
        self._returncode: int | None = None

    @property
    def pid(self) -> int:
        return self._pid

    @property
    def returncode(self) -> int | None:
        if self._returncode is not None:
            return self._returncode
        try:
            os.kill(self._pid, 0)
            return None
        except ProcessLookupError:
            self._returncode = -1
            return -1
        except PermissionError:
            # Process exists but we can't signal it (still alive)
            return None

    def send_signal(self, sig: signal.Signals):
        try:
            os.kill(self._pid, sig)
        except ProcessLookupError:
            pass

    def kill(self):
        try:
            os.kill(self._pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    async def wait(self, timeout: float = 10) -> int:
        deadline = time.monotonic() + timeout
        while self.returncode is None and time.monotonic() < deadline:
            await asyncio.sleep(0.5)
        if self.returncode is None:
            self._returncode = -1
        return self._returncode or -1


@dataclass
class ProcessInfo:
    model_id: str
    process: asyncio.subprocess.Process | AdoptedProcess
    port: int
    memory_budget: int
    started_at: float = field(default_factory=time.time)
    stdout_buffer: deque = field(default_factory=lambda: deque(maxlen=1000))
    stderr_buffer: deque = field(default_factory=lambda: deque(maxlen=1000))
    requests_served: int = 0
    backoff_delay: float = BACKOFF_INITIAL
    adopted: bool = False


class Supervisor:
    def __init__(self, config: StackConfig):
        self.config = config
        self.processes: dict[str, ProcessInfo] = {}
        self._process_lock = asyncio.Lock()  # Protects processes dict from concurrent modifications
        self._monitor_task: asyncio.Task | None = None
        self._db: Database | None = None
        self._stopped_by_user: set[str] = set()
        self._port_map: dict[str, int] = {}
        # Tracked restart tasks so they can be cancelled on shutdown
        self._scheduled_restarts: dict[str, asyncio.Task] = {}
        self.shutdown_event: asyncio.Event = asyncio.Event()
        for svc in config.builtin_services:
            if svc.port:
                self._port_map[svc.id] = svc.port

    def set_db(self, db: "Database"):
        self._db = db

    # --- Port management ---

    async def _resolve_port(self, model_id: str) -> int:
        """Use configured port if available, otherwise auto-allocate."""
        if model_id in self._port_map:
            return self._port_map[model_id]
        async with self._process_lock:
            used = {p.port for p in self.processes.values()}
        port = 8001
        while port in used:
            port += 1
        return port

    # --- State file ---

    async def _write_state(self):
        """Persist running service state to disk."""
        async with self._process_lock:
            state = {}
            for mid, info in self.processes.items():
                # Isolate each process so one bad entry doesn't block the rest
                try:
                    proc = info.process
                    pid = proc.pid if proc else None
                    if pid and (info.process.returncode is None):
                        state[mid] = {
                            "pid": pid,
                            "port": info.port,
                            "started_at": info.started_at,
                            "memory_budget": info.memory_budget,
                        }
                except Exception as e:
                    logger.warning("Skipping state for %s: %s", mid, e)
            try:
                STATE_FILE.write_text(json.dumps(state, indent=2))
            except (OSError, TypeError) as e:
                logger.warning("Failed to write state file: %s", e)

    def _read_state(self) -> dict:
        """Read persisted state from disk."""
        try:
            if STATE_FILE.exists():
                return json.loads(STATE_FILE.read_text())
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("Failed to read state file: %s", e)
        return {}

    def _clear_state(self):
        try:
            STATE_FILE.unlink(missing_ok=True)
        except OSError:
            pass

    # --- Startup reconciliation ---

    async def reconcile(self):
        """On startup, probe known ports and adopt running services.

        Instead of blindly resetting everything to AVAILABLE, check if
        services from a previous session are still alive and re-adopt them.
        """
        if not self._db:
            return

        models = await self._db.list_models()
        previous_state = self._read_state()

        adopted = 0
        reset = 0

        for m in models:
            if m.status not in (ModelStatus.RUNNING, ModelStatus.LOADING):
                continue

            # Try to adopt from previous state
            saved = previous_state.get(m.id)
            port = saved["port"] if saved else self._port_map.get(m.id)

            if port and await self._probe_port(port):
                pid = saved.get("pid") if saved else None
                if pid and self._pid_alive(pid):
                    logger.info(
                        "Adopting running service %s (pid=%d, port=%d)",
                        m.id, pid, port,
                    )
                    info = ProcessInfo(
                        model_id=m.id,
                        process=AdoptedProcess(pid),
                        port=port,
                        memory_budget=saved.get("memory_budget", m.estimated_vram) if saved else m.estimated_vram,
                        started_at=saved.get("started_at", time.time()) if saved else time.time(),
                        adopted=True,
                    )
                    async with self._process_lock:
                        self.processes[m.id] = info
                    await self._db.update_status(m.id, ModelStatus.RUNNING, f"http://localhost:{port}")
                    adopted += 1
                else:
                    # Port responds but PID is dead or unknown — don't adopt to
                    # avoid attaching to a process we didn't start.
                    logger.warning(
                        "Port %d responding for %s but PID %s is not alive; "
                        "skipping adoption and resetting to available",
                        port, m.id,
                        pid if pid else "(none)",
                    )
                    await self._db.update_status(m.id, ModelStatus.AVAILABLE)
                    reset += 1
            else:
                # Service is dead, reset to available
                logger.info(
                    "Service %s was %s but port %s not responding; resetting to available",
                    m.id, m.status.value, port,
                )
                await self._db.update_status(m.id, ModelStatus.AVAILABLE)
                reset += 1

        if adopted or reset:
            logger.info(
                "Reconcile: adopted %d, reset %d",
                adopted, reset,
            )

        self._clear_state()

    @staticmethod
    async def _probe_port(port: int, path: str = "/health") -> bool:
        """HTTP GET a port to check if a service is alive.

        Any HTTP response (even 5xx) means the process is running and the
        port is bound. Only connection failures indicate the service is dead.
        This matters for reconcile: a service returning 503 is still loading
        its model and should not be abandoned.
        """
        import httpx
        for host in ("127.0.0.1", "localhost"):
            try:
                async with httpx.AsyncClient(timeout=3) as client:
                    await client.get(f"http://{host}:{port}{path}")
                    return True
            except (httpx.ConnectError, httpx.TimeoutException):
                pass
        return False

    @staticmethod
    async def _probe_port_with_client(client, port: int, path: str = "/health") -> bool:
        """HTTP GET a port using an existing httpx client."""
        for host in ("127.0.0.1", "localhost"):
            try:
                resp = await client.get(f"http://{host}:{port}{path}")
                if resp.status_code < 500:
                    return True
            except Exception:
                pass
        return False

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True

    # --- Monitoring ---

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
            # Take a snapshot of processes to avoid holding lock during crash handling
            async with self._process_lock:
                processes_snapshot = list(self.processes.items())
            for model_id, info in processes_snapshot:
                if info.process.returncode is not None:
                    await self._handle_crash(model_id, info)
            await asyncio.sleep(2)

    async def _handle_crash(self, model_id: str, info: ProcessInfo):
        exit_code = info.process.returncode
        logger.warning(
            "Model %s exited unexpectedly with code %d",
            model_id, exit_code,
        )

        if self._db:
            await self._db.update_status(model_id, ModelStatus.AVAILABLE)
            await self._db.log_activity(
                "service",
                f"{model_id} crashed",
                description=f"Exited with code {exit_code}",
                service_id=model_id,
                status="error",
                metadata={"exit_code": exit_code},
            )

        async with self._process_lock:
            self.processes.pop(model_id, None)
        await self._write_state()

        if model_id in self._stopped_by_user:
            self._stopped_by_user.discard(model_id)
            logger.info("Model %s was stopped by user; not auto-restarting", model_id)
            return

        delay = info.backoff_delay
        logger.info(
            "Scheduling restart for %s in %.0fs (backoff)", model_id, delay,
        )
        # Cancel any previously scheduled restart for this model
        existing = self._scheduled_restarts.get(model_id)
        if existing and not existing.done():
            existing.cancel()
        task = asyncio.create_task(self._restart_with_backoff(model_id, delay))
        self._scheduled_restarts[model_id] = task
        task.add_done_callback(lambda t, mid=model_id: self._scheduled_restarts.pop(mid, None))

    async def _restart_with_backoff(self, model_id: str, delay: float):
        await asyncio.sleep(delay)

        if model_id in self._stopped_by_user:
            self._stopped_by_user.discard(model_id)
            return

        if not self._db:
            return

        model = await self._db.get_model(model_id)
        if not model:
            logger.warning("Model %s no longer in DB; skipping restart", model_id)
            return

        if model.status in (ModelStatus.RUNNING, ModelStatus.LOADING):
            return

        logger.info("Auto-restarting model %s", model_id)
        try:
            svc = next(
                (s for s in self.config.builtin_services if s.id == model_id), None
            )
            if svc:
                info = await self.start_service(svc, model.estimated_vram)
            else:
                info = await self.start_model(model, model.estimated_vram)
            info.backoff_delay = BACKOFF_INITIAL
            endpoint = f"http://localhost:{info.port}"
            await self._db.update_status(model_id, ModelStatus.RUNNING, endpoint)
            logger.info("Model %s auto-restarted on port %d", model_id, info.port)
        except Exception as e:
            logger.error("Auto-restart failed for %s: %s", model_id, e)
            if self._db:
                await self._db.update_status(model_id, ModelStatus.ERROR)
            next_delay = min(delay * 2, BACKOFF_CAP)
            logger.info("Scheduling retry for %s in %.0fs", model_id, next_delay)
            retry_task = asyncio.create_task(self._restart_with_backoff(model_id, next_delay))
            self._scheduled_restarts[model_id] = retry_task
            retry_task.add_done_callback(lambda t, mid=model_id: self._scheduled_restarts.pop(mid, None))

    # --- Start ---

    async def start_model(
        self, model: ModelInfo, mem_budget: int
    ) -> ProcessInfo:
        profile = get_profile(model.backend)
        port = await self._resolve_port(model.id)
        await self._reap_port_zombies(port)
        spec = profile.build_launch_command(model, port, mem_budget, self.config)

        logger.info("Starting %s: %s", model.id, " ".join(spec.command))

        process = await asyncio.create_subprocess_exec(
            *spec.command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            # Own process group so stop_model's killpg reaches the whole tree —
            # and never the supervisor's own group (which would kill stack.main).
            preexec_fn=os.setpgrp,
        )

        info = ProcessInfo(
            model_id=model.id,
            process=process,
            port=port,
            memory_budget=mem_budget,
        )
        async with self._process_lock:
            self.processes[model.id] = info

        asyncio.create_task(
            self._read_stream(process.stdout, info.stdout_buffer, model.id)
        )
        asyncio.create_task(
            self._read_stream(process.stderr, info.stderr_buffer, model.id)
        )

        await self._write_state()
        if self._db:
            await self._db.log_activity(
                "service",
                f"{model.id} started",
                description=f"Model launched on port {port}",
                service_id=model.id,
                status="success",
                metadata={"port": port},
            )
        # Wait for the service to become ready
        ready = await self._wait_for_ready(model.id, port)
        if not ready:
            logger.warning("Model %s started but not ready; will be monitored by crash recovery", model.id)
        return info

    async def start_service(
        self, service: BuiltinService, mem_budget: int
    ) -> ProcessInfo:
        port = await self._resolve_port(service.id)
        await self._reap_port_zombies(port)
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
            # Start in new process group so we can kill the entire tree
            preexec_fn=os.setpgrp,
        )

        info = ProcessInfo(
            model_id=service.id,
            process=process,
            port=port,
            memory_budget=mem_budget,
        )
        async with self._process_lock:
            self.processes[service.id] = info

        asyncio.create_task(
            self._read_stream(process.stdout, info.stdout_buffer, service.id)
        )
        asyncio.create_task(
            self._read_stream(process.stderr, info.stderr_buffer, service.id)
        )

        await self._write_state()
        if self._db:
            await self._db.log_activity(
                "service",
                f"{service.name or service.id} service started",
                description=f"Runner: {service.runner}, Port: {port}",
                service_id=service.id,
                status="success",
                metadata={"port": port, "runner": service.runner},
            )
        # Wait for the service to become ready
        ready = await self._wait_for_ready(service.id, port, timeout_s=service.startup_timeout_s)
        if not ready:
            logger.warning("Service %s started but not ready; will be monitored by crash recovery", service.id)
        return info

    async def _read_stream(self, stream, buffer, model_id):
        try:
            while True:
                line = await stream.readline()
                if not line:
                    break
                buffer.append(line.decode("utf-8", errors="replace").rstrip())
                # Enforce byte limit
                self._trim_buffer(buffer)
        except Exception as exc:
            logger.warning("Stream reader for %s failed: %s", model_id, exc)

    async def _wait_for_ready(
        self, model_id: str, port: int, timeout_s: float = 60.0
    ) -> bool:
        """Poll a service's health endpoint until it responds or times out."""
        import httpx
        deadline = time.monotonic() + timeout_s
        async with httpx.AsyncClient(timeout=5) as client:
            while time.monotonic() < deadline:
                if self.shutdown_event.is_set():
                    return False
                for host in ("127.0.0.1", "localhost"):
                    try:
                        resp = await client.get(f"http://{host}:{port}/health")
                        if resp.status_code < 500:
                            logger.info("Service %s is ready on port %d", model_id, port)
                            return True
                        # Check if the service reports a permanent failure
                        try:
                            body = resp.json()
                            if body.get("permanently_failed") or body.get("status") == "stopped":
                                logger.warning("Service %s reports %s — not waiting", model_id, body.get("status"))
                                return False
                        except Exception:
                            pass
                    except Exception:
                        pass
                await asyncio.sleep(3)
        logger.warning("Service %s did not become ready within %.0fs", model_id, timeout_s)
        return False

    @staticmethod
    def _trim_buffer(buffer: deque):
        """Trim buffer from the left until total byte size is under _MAX_BUFFER_BYTES."""
        total = sum(len(line.encode()) for line in buffer)
        while total > _MAX_BUFFER_BYTES and buffer:
            removed = buffer.popleft()
            total -= len(removed.encode())

    # --- Stop ---

    async def stop_model(self, model_id: str) -> bool:
        async with self._process_lock:
            info = self.processes.get(model_id)
            if not info:
                return False

        self._stopped_by_user.add(model_id)

        pid = info.process.pid
        pgid = self._get_pgid(pid)
        # Safety: never signal our own process group — that would take down the
        # supervisor (stack.main) and every service. Can happen for an adopted
        # process or one launched without its own group; fall back to the PID.
        if pgid is not None and pgid == os.getpgrp():
            logger.warning(
                "%s shares the supervisor's process group (pgid %d); signaling "
                "the process directly instead of the group", model_id, pgid,
            )
            pgid = None
        logger.info("Stopping %s (PID %d, PGID %d)", model_id, pid, pgid or 0)

        # Try graceful shutdown — kill the process group to catch children
        if pgid:
            try:
                os.killpg(pgid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                try:
                    info.process.send_signal(signal.SIGTERM)
                except ProcessLookupError:
                    pass
        else:
            try:
                info.process.send_signal(signal.SIGTERM)
            except ProcessLookupError:
                pass

        try:
            await asyncio.wait_for(info.process.wait(), timeout=10)
        except asyncio.TimeoutError:
            logger.warning("%s did not exit, force-killing process group", model_id)
            if pgid:
                try:
                    os.killpg(pgid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    info.process.kill()
            else:
                info.process.kill()
            try:
                await asyncio.wait_for(info.process.wait(), timeout=5)
            except asyncio.TimeoutError:
                pass

        async with self._process_lock:
            self.processes.pop(model_id, None)
        await self._write_state()
        if self._db:
            await self._db.log_activity(
                "service",
                f"{model_id} stopped",
                description="Service stopped by user",
                service_id=model_id,
                status="info",
            )
        return True

    async def drain(self, timeout: float = 30.0):
        """Wait for active processes to finish in-flight work before shutdown.

        Uses a simple heuristic: processes started within the last 60 seconds
        are considered potentially still doing initial work. Waits up to
        *timeout* seconds for them to stabilize.
        """
        cutoff = time.time() - 60.0
        async with self._process_lock:
            active = [
                mid for mid, info in self.processes.items()
                if info.process.returncode is None and info.started_at > cutoff
            ]
        if not active:
            return
        logger.info(
            "Draining %d recently-started process(es): %s",
            len(active), ", ".join(active),
        )
        deadline = time.monotonic() + timeout
        while active and time.monotonic() < deadline:
            still_active = []
            async with self._process_lock:
                for mid in active:
                    info = self.processes.get(mid)
                    if info and info.process.returncode is None and info.started_at > cutoff:
                        still_active.append(mid)
            if not still_active:
                break
            active = still_active
            await asyncio.sleep(1.0)
        if active:
            logger.warning("Drain timed out with %d process(es) still active", len(active))

    async def stop_all(self):
        """Gracefully stop all services and persist state."""
        self.shutdown_event.set()

        # Cancel any pending restart tasks to prevent orphaned processes
        for mid, task in list(self._scheduled_restarts.items()):
            task.cancel()
        self._scheduled_restarts.clear()

        await self.drain()

        async with self._process_lock:
            model_ids = list(self.processes.keys())
        for model_id in model_ids:
            await self.stop_model(model_id)
        self._clear_state()

    @staticmethod
    async def _reap_port_zombies(port: int):
        """Kill any orphaned Stack runner process holding a port before starting a new service."""
        import subprocess
        try:
            result = subprocess.run(
                ["lsof", "-ti", f":{port}"],
                capture_output=True, text=True, timeout=5,
            )
            pids = [p for p in result.stdout.strip().split("\n") if p.strip()]
            for pid_str in pids:
                pid = int(pid_str.strip())
                if pid != os.getpid():
                    if not _is_stack_runner(pid):
                        logger.warning(
                            "Port %d held by pid %d but it's not a Stack runner — skipping",
                            port, pid,
                        )
                        continue
                    logger.warning("Reaping zombie on port %d (pid %d)", port, pid)
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        pass
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

    @staticmethod
    def _get_pgid(pid: int) -> int | None:
        """Get process group ID for a PID."""
        try:
            return os.getpgid(pid)
        except (ProcessLookupError, PermissionError):
            return None

    # --- Query ---

    def get_info(self, model_id: str) -> ProcessInfo | None:
        return self.processes.get(model_id)

    def is_running(self, model_id: str) -> bool:
        info = self.processes.get(model_id)
        return info is not None and info.process.returncode is None

    def get_uptime(self, model_id: str) -> int:
        info = self.processes.get(model_id)
        return int(time.time() - info.started_at) if info else 0

    def get_logs(self, model_id: str, lines: int = 100, max_bytes: int | None = None) -> list[str]:
        info = self.processes.get(model_id)
        if not info:
            return []
        result = list(info.stdout_buffer)[-lines:] + list(info.stderr_buffer)[-lines:]
        if max_bytes is not None:
            total = 0
            trimmed = []
            for line in reversed(result):
                total += len(line.encode())
                if total > max_bytes:
                    break
                trimmed.append(line)
            result = list(reversed(trimmed))
        return result
