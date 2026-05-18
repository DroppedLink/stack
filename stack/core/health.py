"""Health check logic for /healthz endpoint."""

import time

from stack.models import HealthzCheck, HealthzResponse

_start_time: float = time.monotonic()


def compute_health(
    arbiter_ok: bool,
    supervisor_ok: bool,
    db_ok: bool,
    services_running: int,
    services_total: int,
) -> HealthzResponse:
    checks = [
        HealthzCheck(name="arbiter", healthy=arbiter_ok, detail="memory scan active"),
        HealthzCheck(name="supervisor", healthy=supervisor_ok, detail="process monitor active"),
        HealthzCheck(name="database", healthy=db_ok, detail="connected"),
    ]
    all_ok = all(c.healthy for c in checks)
    return HealthzResponse(
        status="ok" if all_ok else "degraded",
        uptime_seconds=time.monotonic() - _start_time,
        checks=checks,
        services_running=services_running,
        services_total=services_total,
    )
