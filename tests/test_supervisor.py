"""Supervisor process-group / port-reaping safety tests.

Regression coverage for the start_model orphan + port-leak fix: ad-hoc models
launched via start_model must run in their own process group (so stop_model's
killpg reaches the whole tree and never the supervisor's own group), and the
port must be reaped before launch — mirroring start_service.
"""

import os
import signal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from stack.config import StackConfig
from stack.core.supervisor import ProcessInfo, Supervisor
from stack.models import Backend, ModelInfo, ModelType

GB = 1024**3


async def test_start_model_uses_own_process_group_and_reaps_port():
    sup = Supervisor(StackConfig())
    model = ModelInfo(
        id="adhoc", name="Adhoc", type=ModelType.LLM,
        path="/tmp/m", backend=Backend.VLLM,
    )

    fake_proc = MagicMock()
    fake_proc.returncode = None
    fake_proc.pid = 4242
    fake_proc.stdout = None
    fake_proc.stderr = None

    fake_profile = MagicMock()
    fake_profile.build_launch_command.return_value = SimpleNamespace(command=["true"])

    with patch("stack.core.supervisor.get_profile", return_value=fake_profile), \
         patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=fake_proc)) as m_exec, \
         patch.object(sup, "_resolve_port", new=AsyncMock(return_value=8099)), \
         patch.object(sup, "_reap_port_zombies", new=AsyncMock()) as m_reap, \
         patch.object(sup, "_read_stream", new=AsyncMock()), \
         patch.object(sup, "_wait_for_ready", new=AsyncMock(return_value=True)), \
         patch.object(sup, "_write_state", new=AsyncMock()):
        await sup.start_model(model, 10 * GB)

    # Port reaped before launch...
    m_reap.assert_awaited_once_with(8099)
    # ...and the child is launched in its own process group.
    assert m_exec.await_count == 1
    assert m_exec.await_args.kwargs.get("preexec_fn") is os.setpgrp


async def test_stop_model_never_signals_supervisors_own_group():
    """If a process shares the supervisor's group, stop_model must signal the
    PID directly — never killpg, which would take down stack.main."""
    sup = Supervisor(StackConfig())
    fake_proc = MagicMock()
    fake_proc.pid = 5252
    fake_proc.returncode = None
    fake_proc.wait = AsyncMock(return_value=0)
    fake_proc.send_signal = MagicMock()
    sup.processes["adhoc"] = ProcessInfo(
        model_id="adhoc", process=fake_proc, port=8099, memory_budget=0,
    )

    with patch.object(sup, "_get_pgid", return_value=os.getpgrp()), \
         patch("os.killpg") as m_killpg, \
         patch.object(sup, "_write_state", new=AsyncMock()):
        result = await sup.stop_model("adhoc")

    assert result is True
    m_killpg.assert_not_called()
    fake_proc.send_signal.assert_called_with(signal.SIGTERM)


async def test_stop_model_kills_process_group_when_separate():
    """Normal case: a process in its own group is stopped via killpg."""
    sup = Supervisor(StackConfig())
    fake_proc = MagicMock()
    fake_proc.pid = 6363
    fake_proc.returncode = None
    fake_proc.wait = AsyncMock(return_value=0)
    fake_proc.send_signal = MagicMock()
    sup.processes["adhoc"] = ProcessInfo(
        model_id="adhoc", process=fake_proc, port=8099, memory_budget=0,
    )

    separate_pgid = os.getpgrp() + 99999  # not the supervisor's group
    with patch.object(sup, "_get_pgid", return_value=separate_pgid), \
         patch("os.killpg") as m_killpg, \
         patch.object(sup, "_write_state", new=AsyncMock()):
        result = await sup.stop_model("adhoc")

    assert result is True
    m_killpg.assert_any_call(separate_pgid, signal.SIGTERM)
