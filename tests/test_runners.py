"""Unit tests for the ACE-Step + diffusers runner pure helpers.

These guard the most-recently-churned subsystems (the ACE-Step REST rewrite and
the ERNIE image swap) without needing a live model.
"""

import stack.runners.acestep_server as ace
import stack.runners.diffusers_server as diff


def test_acestep_payload_instrumental_and_aliases():
    p = ace._build_release_payload({
        "caption": "lofi beats", "lyrics": "[Instrumental]", "duration": 12,
        "bpm": 90, "key": "C", "negative_prompt": "NO USER INPUT",
        "language": "en", "inference_steps": 8, "guidance_scale": 7.0,
    })
    assert p["audio_format"] == "wav"        # WAV on aarch64; transcoded to mp3 after
    assert p["lyrics"] == "[instrumental]"   # marker canonicalized (was "[Instrumental]")
    assert p["caption"] == "lofi beats"      # alias -> prompt
    assert p["duration"] == 12.0             # alias -> audio_duration (float)
    assert p["bpm"] == 90 and p["key"] == "C"
    assert "lm_negative_prompt" not in p     # the "NO USER INPUT" placeholder is dropped
    # thinking / chain-of-thought are gated on the LM being ready (False at import)
    assert p["thinking"] is False


def test_acestep_payload_real_negative_prompt_kept():
    p = ace._build_release_payload({
        "caption": "x", "lyrics": "real lyrics here", "negative_prompt": "no drums",
    })
    assert p["lm_negative_prompt"] == "no drums"
    assert p["lyrics"] != "[instrumental]"   # real lyrics not treated as instrumental


def test_acestep_resolve_local_path():
    # ACE-Step returns audio as a /v1/audio?path=<urlencoded> URL
    assert ace._resolve_local_path("/v1/audio?path=%2Ftmp%2Fa%20b.wav") == "/tmp/a b.wav"
    assert ace._resolve_local_path("/tmp/x.wav") == "/tmp/x.wav"  # bare path passthrough
    assert ace._resolve_local_path("") is None


def test_diffusers_pipeline_defaults():
    # ERNIE-Image-Turbo is distilled: 8 steps, no CFG
    d = diff._get_defaults("ErnieImagePipeline")
    assert d["steps"] == 8 and d["guidance_scale"] == 1.0
    # unknown pipeline -> generic fallback
    assert diff._get_defaults("SomethingUnknown") == diff._GENERIC_DEFAULTS
