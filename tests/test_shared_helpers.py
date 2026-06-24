"""Unit tests for the deduplicated shared helpers.

Covers stack/core/_lru_cache.py, lora.py, media_serving.py, music_generation.py
and the public API of the three refactored caches.
"""

import json

import pytest
from fastapi import HTTPException

from stack.core._lru_cache import LRUCache
from stack.core.lora import scan_loras
from stack.core.media_serving import convert_audio_format
from stack.core.music_generation import build_acestep_caption
from stack.core.music_cache import music_cache
from stack.models import LoRAModel, MusicConfig


# --- LRUCache base ---

def test_lrucache_evicts_oldest_over_capacity():
    c = LRUCache(max_size=2, ttl=3600)
    c.put_by_key("a", 1)
    c.put_by_key("b", 2)
    c.put_by_key("c", 3)  # evicts "a" (oldest)
    assert c.get_by_key("a") is None
    assert c.get_by_key("b") == 2
    assert c.get_by_key("c") == 3
    assert c.size == 2


def test_lrucache_get_refreshes_recency():
    c = LRUCache(max_size=2, ttl=3600)
    c.put_by_key("a", 1)
    c.put_by_key("b", 2)
    assert c.get_by_key("a") == 1  # "a" now most-recent
    c.put_by_key("c", 3)           # evicts "b", not "a"
    assert c.get_by_key("a") == 1
    assert c.get_by_key("b") is None


def test_lrucache_ttl_expiry():
    c = LRUCache(max_size=4, ttl=0)  # everything immediately stale
    c.put_by_key("a", 1)
    assert c.get_by_key("a") is None


def test_music_cache_public_api_roundtrip():
    music_cache.clear()
    key = dict(caption="x", lyrics="y", bpm=120, duration=30, key="C",
               time_signature="4/4", seed=42, lora_name=None, lora_strength=1.0)
    assert music_cache.get(**key) is None
    music_cache.put(**key, generation_id="g1", audio_path="/tmp/g1.mp3")
    assert music_cache.get(**key) == ("g1", "/tmp/g1.mp3")
    music_cache.clear()


# --- scan_loras ---

def test_scan_loras_none_or_missing(tmp_path):
    assert scan_loras(None) == []
    assert scan_loras(tmp_path / "does-not-exist") == []


def test_scan_loras_reads_adapter_dirs(tmp_path):
    good = tmp_path / "eurobeats"
    good.mkdir()
    (good / "adapter_config.json").write_text("{}")
    (good / "adapter_model.safetensors").write_bytes(b"\x00" * 2048)
    (good / "meta.json").write_text(json.dumps(
        {"display_name": "Euro", "trigger_words": "Eurobeats",
         "recommended_strength": 0.8, "description": "fast"}))
    # missing weights -> skipped
    bad = tmp_path / "incomplete"
    bad.mkdir()
    (bad / "adapter_config.json").write_text("{}")

    result = scan_loras(tmp_path)
    assert len(result) == 1
    m = result[0]
    assert isinstance(m, LoRAModel)
    assert m.name == "eurobeats"
    assert m.display_name == "Euro"
    assert m.trigger_words == "Eurobeats"
    assert m.strength == 0.8


# --- convert_audio_format ---

def test_convert_audio_format_wav_passthrough():
    data = b"RIFFfake"
    out, ct = convert_audio_format(data, "audio/wav", "wav")
    assert out is data and ct == "audio/wav"


def test_convert_audio_format_rejects_bad_format():
    with pytest.raises(HTTPException) as exc:
        convert_audio_format(b"x", "audio/wav", "flac")
    assert exc.value.status_code == 422


# --- build_acestep_caption ---

def test_build_acestep_caption_uses_explicit_caption():
    cfg = MusicConfig(caption="my custom caption", genre="Rock")
    assert build_acestep_caption(cfg) == "my custom caption"


def test_build_acestep_caption_falls_back_to_parts():
    cfg = MusicConfig(genre="Jazz", mood="Mellow")
    out = build_acestep_caption(cfg)
    assert "Jazz" in out and "Mellow mood" in out


def test_build_acestep_caption_default():
    assert build_acestep_caption(MusicConfig()) == "Pop music"
