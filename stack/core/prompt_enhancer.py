"""Image prompt enhancement via the in-cluster LLM (the running 122B).

Stands in for ERNIE-Image-Turbo's bundled ~3B prompt-enhancer (which we don't
load, to save ~7GB): a short user prompt is expanded into a rich visual caption
by the already-running LLM, then fed to the image model. The instruction mirrors
ERNIE's own PE chat template. Falls back to the raw prompt on any failure so
image generation never breaks.
"""

import json
import logging

import httpx

logger = logging.getLogger(__name__)

# Same target the main app proxies /api/v1/llm/* to (the vLLM OpenAI endpoint).
_LLM_BASE = "http://127.0.0.1:8000"
_served_model: str | None = None

# Translated from ERNIE-Image-Turbo's pe_tokenizer chat_template.jinja.
_SYSTEM_PROMPT = (
    "You are a professional text-to-image prompt enhancement assistant. You will "
    "receive a short image description and a target resolution. Expand it into a "
    "single rich, detailed visual description that helps a text-to-image model "
    "generate a high-quality image. Output only the enhanced description — no "
    "explanations, no prefixes."
)


async def _get_served_model(client: httpx.AsyncClient) -> str | None:
    global _served_model
    if _served_model:
        return _served_model
    try:
        resp = await client.get("/v1/models", timeout=10)
        if resp.status_code == 200:
            data = resp.json().get("data") or []
            if data:
                _served_model = data[0].get("id")
    except (httpx.HTTPError, ValueError):
        pass
    return _served_model


async def enhance_image_prompt(
    prompt: str, width: int = 1024, height: int = 1024, timeout: float = 60.0
) -> str | None:
    """Return an LLM-enhanced caption for *prompt*, or None on any failure.

    Callers should fall back to the original prompt when this returns None.
    """
    prompt = (prompt or "").strip()
    if not prompt:
        return None
    try:
        async with httpx.AsyncClient(base_url=_LLM_BASE) as client:
            model = await _get_served_model(client)
            if not model:
                logger.info("Prompt enhancement skipped: no served LLM model available")
                return None
            body = {
                "model": model,
                "messages": [
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": json.dumps(
                            {"prompt": prompt, "width": width, "height": height},
                            ensure_ascii=False,
                        ),
                    },
                ],
                "max_tokens": 400,
                "temperature": 0.6,
                "top_p": 0.95,
                # qwen3: skip the chain-of-thought trace for a fast, clean caption
                "chat_template_kwargs": {"enable_thinking": False},
            }
            resp = await client.post("/v1/chat/completions", json=body, timeout=timeout)
            if resp.status_code != 200:
                logger.warning(
                    "Prompt enhancement failed: HTTP %d %s", resp.status_code, resp.text[:200]
                )
                return None
            text = (resp.json()["choices"][0]["message"]["content"] or "").strip()
            return text or None
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
        logger.warning("Prompt enhancement error: %s", e)
        return None
