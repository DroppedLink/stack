"""Shared LoRA discovery helper.

Scans a LoRA directory for valid adapters and returns ``LoRAModel`` records.
Extracted from the duplicated ``list_loras`` implementations in the music and
image routers so both share a single source of truth.
"""

import json
from pathlib import Path

from stack.models import LoRAModel


def scan_loras(lora_dir: Path | None) -> list[LoRAModel]:
    """Scan ``lora_dir`` for valid LoRA adapters.

    Returns an empty list if ``lora_dir`` is None or not a directory. For each
    subdirectory (in sorted order) that is a directory AND has an
    ``adapter_config.json`` AND one of ``adapter_model.safetensors`` /
    ``pytorch_lora_weights.safetensors``, reads an optional ``meta.json`` and
    builds a ``LoRAModel``. Callers slice/serialize the returned list.
    """
    if lora_dir is None or not lora_dir.is_dir():
        return []
    results: list[LoRAModel] = []
    for d in sorted(lora_dir.iterdir()):
        if not d.is_dir():
            continue
        has_config = (d / "adapter_config.json").exists()
        has_weights = (d / "adapter_model.safetensors").exists() or (d / "pytorch_lora_weights.safetensors").exists()
        if not has_config or not has_weights:
            continue
        weights_path = d / "adapter_model.safetensors" if (d / "adapter_model.safetensors").exists() else d / "pytorch_lora_weights.safetensors"
        meta = {}
        meta_path = d / "meta.json"
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text())
            except json.JSONDecodeError:
                pass
        size_mb = round(weights_path.stat().st_size / (1024 * 1024), 1)
        results.append(LoRAModel(
            name=d.name,
            display_name=meta.get("display_name", d.name),
            trigger_words=meta.get("trigger_words", ""),
            strength=meta.get("recommended_strength", 1.0),
            size_mb=size_mb,
            description=meta.get("description", ""),
        ))
    return results
