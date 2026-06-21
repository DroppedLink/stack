"""vLLM proxy with thinking/fast mode routing and request logging.

Replaces the Docker-based vllm-proxy. Binds to port 8000 to maintain
the same endpoint URLs that clients currently use.

Thinking mode (default):  POST /v1/thinking/chat/completions
Fast mode (no thinking):  POST /v1/fast/chat/completions
Direct passthrough:       POST /v1/chat/completions
Models list:              GET  /v1/models
Request log:              GET  /requests

All endpoints proxy to vLLM on port 8888.
"""

import json
import logging
import os
import time
from collections import deque
from dataclasses import dataclass, field

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import Response, StreamingResponse

VLLM_BASE_URL = os.environ.get("VLLM_BASE_URL", "http://127.0.0.1:8888")
PROXY_PORT = int(os.environ.get("LLM_PROXY_PORT", "8000"))

logger = logging.getLogger("stack.llm_proxy")

app = FastAPI(title="Stack LLM Proxy")

client: httpx.AsyncClient | None = None

HOP_HEADERS = {
    "host", "transfer-encoding", "connection",
    "keep-alive", "upgrade", "proxy-connection",
}

MAX_LOG_ENTRIES = 100
_ACCUMULATE_LIMIT = 65536  # cap accumulated SSE bytes per stream


@dataclass
class _LogEntry:
    timestamp: float
    mode: str
    prompt_preview: str
    response_preview: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float
    status: str
    error_message: str = ""


_request_log: deque[_LogEntry] = deque(maxlen=MAX_LOG_ENTRIES)


def _extract_prompt_preview(body: bytes) -> str:
    try:
        data = json.loads(body)
        messages = data.get("messages", [])
        for msg in reversed(messages):
            if msg.get("role") == "user":
                content = msg.get("content", "")
                return content[:100]
    except (json.JSONDecodeError, ValueError):
        pass
    return ""


def _parse_sse_response(accumulated: bytes) -> tuple[str, int, int]:
    """Parse accumulated SSE bytes to extract response preview and token counts."""
    content_parts: list[str] = []
    prompt_tokens = 0
    completion_tokens = 0
    text = accumulated.decode("utf-8", errors="replace")
    for line in text.split("\n"):
        line = line.strip()
        if not line.startswith("data: "):
            continue
        payload = line[6:]
        if payload == "[DONE]":
            continue
        try:
            data = json.loads(payload)
            choices = data.get("choices", [])
            if choices:
                delta = choices[0].get("delta", {})
                c = delta.get("content")
                if c:
                    content_parts.append(c)
            usage = data.get("usage")
            if usage:
                prompt_tokens = usage.get("prompt_tokens", 0)
                completion_tokens = usage.get("completion_tokens", 0)
        except (json.JSONDecodeError, IndexError):
            continue
    preview = "".join(content_parts)[:100]
    return preview, prompt_tokens, completion_tokens


def _clean_headers(headers: dict) -> dict:
    return {k: v for k, v in headers.items() if k.lower() not in HOP_HEADERS}


async def _modify_body(body: bytes, enable_thinking: bool) -> bytes:
    if not body:
        return body
    data = json.loads(body)
    if "chat_template_kwargs" not in data:
        data["chat_template_kwargs"] = {}
    data["chat_template_kwargs"]["enable_thinking"] = enable_thinking
    return json.dumps(data).encode("utf-8")


async def _stream_request(path: str, headers: dict, body: bytes, mode: str, prompt_preview: str, start: float) -> StreamingResponse:
    req = client.build_request(method="POST", url=f"/{path}", headers=headers, content=body)
    response = await client.send(req, stream=True)

    accumulated = bytearray()

    async def generate():
        try:
            async for chunk in response.aiter_bytes():
                if len(accumulated) < _ACCUMULATE_LIMIT:
                    accumulated.extend(chunk)
                yield chunk
        except Exception as exc:
            logger.warning("LLM proxy stream interrupted: %s", exc)
            raise
        finally:
            preview, ptokens, ctokens = _parse_sse_response(bytes(accumulated))
            latency_ms = (time.time() - start) * 1000
            _request_log.append(_LogEntry(
                timestamp=start, mode=mode, prompt_preview=prompt_preview,
                response_preview=preview, prompt_tokens=ptokens,
                completion_tokens=ctokens, latency_ms=round(latency_ms, 1),
                status="success",
            ))
            await response.aclose()

    return StreamingResponse(
        generate(),
        status_code=response.status_code,
        media_type=response.headers.get("content-type", "text/event-stream"),
    )


async def _buffered_request(path: str, headers: dict, body: bytes) -> Response:
    response = await client.request(method="POST", url=f"/{path}", headers=headers, content=body)
    return Response(
        content=response.content,
        status_code=response.status_code,
        headers=_clean_headers(dict(response.headers)),
    )


async def proxy_request(request: Request, path: str, enable_thinking: bool | None = None, mode: str = "direct"):
    start = time.time()
    body = await request.body()
    headers = _clean_headers(dict(request.headers))

    prompt_preview = _extract_prompt_preview(body)

    if enable_thinking is not None:
        try:
            body = await _modify_body(body, enable_thinking)
        except (json.JSONDecodeError, ValueError):
            return Response(content="Invalid JSON in request body", status_code=400)
        headers["content-length"] = str(len(body))

    try:
        is_stream = body and json.loads(body).get("stream", False)
    except (json.JSONDecodeError, ValueError):
        is_stream = False

    try:
        if is_stream:
            result = await _stream_request(path, headers, body, mode, prompt_preview, start)
            return result
        else:
            result = await _buffered_request(path, headers, body)
            latency_ms = (time.time() - start) * 1000

            response_preview = ""
            prompt_tokens = 0
            completion_tokens = 0
            try:
                resp_data = json.loads(result.body)
                choices = resp_data.get("choices", [])
                if choices:
                    content = choices[0].get("message", {}).get("content") or ""
                    response_preview = content[:100]
                usage = resp_data.get("usage", {})
                prompt_tokens = usage.get("prompt_tokens", 0)
                completion_tokens = usage.get("completion_tokens", 0)
            except (json.JSONDecodeError, ValueError):
                pass

            _request_log.append(_LogEntry(
                timestamp=start, mode=mode, prompt_preview=prompt_preview,
                response_preview=response_preview, prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens, latency_ms=round(latency_ms, 1),
                status="success" if result.status_code < 400 else "error",
            ))
            return result
    except httpx.ConnectError:
        latency_ms = (time.time() - start) * 1000
        _request_log.append(_LogEntry(
            timestamp=start, mode=mode, prompt_preview=prompt_preview,
            response_preview="", prompt_tokens=0, completion_tokens=0,
            latency_ms=round(latency_ms, 1), status="error",
            error_message="Backend unavailable",
        ))
        return Response(content="vLLM backend unavailable", status_code=502)
    except httpx.TimeoutException:
        latency_ms = (time.time() - start) * 1000
        _request_log.append(_LogEntry(
            timestamp=start, mode=mode, prompt_preview=prompt_preview,
            response_preview="", prompt_tokens=0, completion_tokens=0,
            latency_ms=round(latency_ms, 1), status="error",
            error_message="Backend timeout",
        ))
        return Response(content="vLLM backend timeout", status_code=504)


@app.post("/v1/thinking/chat/completions")
async def thinking_chat(request: Request):
    return await proxy_request(request, "v1/chat/completions", enable_thinking=True, mode="thinking")


@app.post("/v1/fast/chat/completions")
async def fast_chat(request: Request):
    return await proxy_request(request, "v1/chat/completions", enable_thinking=False, mode="fast")


@app.post("/v1/chat/completions")
async def direct_chat(request: Request):
    return await proxy_request(request, "v1/chat/completions")


@app.get("/v1/models")
@app.get("/v1/models/{path:path}")
async def proxy_models(request: Request, path: str = ""):
    full_path = f"v1/models/{path}" if path else "v1/models"
    headers = _clean_headers(dict(request.headers))
    try:
        response = await client.request(method="GET", url=f"/{full_path}", headers=headers)
        return Response(
            content=response.content,
            status_code=response.status_code,
            headers=_clean_headers(dict(response.headers)),
        )
    except httpx.ConnectError:
        return Response(content="vLLM backend unavailable", status_code=502)


@app.get("/health")
async def health():
    try:
        resp = await client.get("v1/models", timeout=5)
        return {"status": "ok", "vllm_backend": VLLM_BASE_URL}
    except (httpx.ConnectError, httpx.TimeoutException):
        return Response(
            content=json.dumps({"status": "unavailable", "vllm_backend": VLLM_BASE_URL}),
            status_code=503,
            media_type="application/json",
        )


@app.get("/requests")
async def get_requests():
    return [
        {
            "timestamp": entry.timestamp,
            "mode": entry.mode,
            "prompt_preview": entry.prompt_preview,
            "response_preview": entry.response_preview,
            "prompt_tokens": entry.prompt_tokens,
            "completion_tokens": entry.completion_tokens,
            "latency_ms": entry.latency_ms,
            "status": entry.status,
            "error_message": entry.error_message,
        }
        for entry in reversed(_request_log)
    ]


@app.on_event("startup")
async def startup():
    global client
    client = httpx.AsyncClient(
        base_url=VLLM_BASE_URL,
        timeout=httpx.Timeout(300.0, connect=30.0),
    )


@app.on_event("shutdown")
async def shutdown():
    if client:
        await client.aclose()


if __name__ == "__main__":
    logger.info("Stack LLM Proxy on port %d -> %s", PROXY_PORT, VLLM_BASE_URL)
    # Bind to loopback only: the proxy is reached via the main app on
    # 127.0.0.1:8000 and exposes unauthenticated request-log previews, so it
    # must not be directly reachable from other hosts.
    uvicorn.run(app, host=os.environ.get("LLM_PROXY_HOST", "127.0.0.1"), port=PROXY_PORT)
