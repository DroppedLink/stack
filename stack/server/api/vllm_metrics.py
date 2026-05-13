"""Parse vLLM Prometheus metrics for the Stack API."""

import time

import httpx

VLLM_METRICS_URL = "http://127.0.0.1:8888/metrics"


def _parse_prometheus(text: str) -> dict[str, float]:
    """Parse Prometheus exposition format into {metric_name: value}."""
    result = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        name_part = parts[0]
        if 'le="' in name_part:
            continue
        base_name = name_part.split("{")[0]
        try:
            result[base_name] = float(parts[-1])
        except ValueError:
            continue
    return result


def _build_stats(metrics: dict[str, float]) -> dict:
    running = int(metrics.get("vllm:num_requests_running", 0))
    waiting = int(metrics.get("vllm:num_requests_waiting", 0))
    preempted = int(metrics.get("vllm:num_requests_preempted", 0))
    completed = int(metrics.get("vllm:request_success_total", 0))

    prompt_tokens = int(metrics.get("vllm:prompt_tokens_total", 0))
    gen_tokens = int(metrics.get("vllm:generation_tokens_total", 0))

    kv_usage = metrics.get("vllm:kv_cache_usage_perc", 0.0)
    gpu_mem = int(metrics.get("vllm:gpu_memory_usage_bytes", 0))

    ttft_sum = metrics.get("vllm:time_to_first_token_seconds_sum", 0.0)
    ttft_count = metrics.get("vllm:time_to_first_token_seconds_count", 0.0)
    avg_ttft = ttft_sum / ttft_count if ttft_count > 0 else 0.0

    e2e_sum = metrics.get("vllm:e2e_request_latency_seconds_sum", 0.0)
    e2e_count = metrics.get("vllm:e2e_request_latency_seconds_count", 0.0)
    avg_e2e = e2e_sum / e2e_count if e2e_count > 0 else 0.0

    return {
        "requests_running": running,
        "requests_waiting": waiting,
        "requests_preempted": preempted,
        "requests_completed_total": completed,
        "prompt_tokens_total": prompt_tokens,
        "generation_tokens_total": gen_tokens,
        "kv_cache_usage_percent": round(kv_usage, 2),
        "gpu_memory_bytes": gpu_mem,
        "avg_ttft_seconds": round(avg_ttft, 4),
        "avg_e2e_seconds": round(avg_e2e, 4),
        "fetched_at": time.time(),
    }


async def fetch_vllm_stats() -> dict | None:
    """Fetch and parse vLLM Prometheus metrics. Returns None on failure."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(VLLM_METRICS_URL)
            resp.raise_for_status()
    except (httpx.ConnectError, httpx.TimeoutException, httpx.HTTPStatusError):
        return None

    metrics = _parse_prometheus(resp.text)
    return _build_stats(metrics)
