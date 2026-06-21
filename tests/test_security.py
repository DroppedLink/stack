"""Regression tests for the security-hardening changes.

Covers: path-traversal containment helpers, constant-time API-key check +
open-by-default warning, the LLM-proxy /requests block, SSRF scheme/port
allow-listing, and the sample-upload extension allowlist.
"""

import io
import logging
import socket

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from starlette.datastructures import UploadFile

from stack.core.paths import safe_join, assert_within


# --- Path traversal containment (stack/core/paths.py) ---

def test_safe_join_in_bounds(tmp_path):
    (tmp_path / "a.wav").write_bytes(b"x")
    assert safe_join(tmp_path, "a.wav") == (tmp_path / "a.wav").resolve()


def test_safe_join_rejects_dotdot(tmp_path):
    with pytest.raises(ValueError):
        safe_join(tmp_path, "../../etc/passwd")


def test_safe_join_rejects_absolute(tmp_path):
    with pytest.raises(ValueError):
        safe_join(tmp_path, "/etc/passwd")


def test_assert_within_in_bounds(tmp_path):
    f = tmp_path / "sub" / "f.bin"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"x")
    assert assert_within(tmp_path, f) == f.resolve()


def test_assert_within_rejects_escape(tmp_path):
    with pytest.raises(ValueError):
        assert_within(tmp_path / "base", tmp_path / "other" / "f")


# --- Constant-time API key check + open-by-default warning (auth.py) ---

def test_key_is_valid(monkeypatch):
    from stack.server.api import auth
    real = auth.hmac.compare_digest
    calls = []

    def spy(a, b):
        calls.append((a, b))
        return real(a, b)

    auth.init_auth(["secret", "second"])
    try:
        assert auth.key_is_valid("secret") is True
        assert auth.key_is_valid("second") is True
        assert auth.key_is_valid("wrong") is False
        assert auth.key_is_valid("") is False

        # Constant-time property: compare_digest is called for EVERY configured
        # key with no short-circuit, even when the first key already matches.
        # Use a list (deterministic order, unlike a hash-seed-dependent set) and
        # match the FIRST element, so a short-circuit regression -> 1 call while
        # the correct full iteration -> 3 calls.
        monkeypatch.setattr(auth, "_valid_keys", ["first", "second", "third"])
        monkeypatch.setattr(auth.hmac, "compare_digest", spy)
        assert auth.key_is_valid("first") is True
        assert len(calls) == 3
    finally:
        auth.init_auth([])
    # No keys configured -> nothing is valid.
    assert auth.key_is_valid("anything") is False


def test_key_is_valid_non_ascii_returns_false():
    # A non-ASCII candidate must return False, not raise TypeError (which would
    # surface as a 500 instead of a 401).
    from stack.server.api import auth
    auth.init_auth(["secret"])
    try:
        assert auth.key_is_valid("café") is False
        assert auth.key_is_valid("\x80\xff") is False
    finally:
        auth.init_auth([])


def test_init_auth_warns_when_no_keys(caplog):
    from stack.server.api import auth
    with caplog.at_level(logging.WARNING, logger="stack.auth"):
        auth.init_auth([])
    assert "No API keys configured" in caplog.text

    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="stack.auth"):
        auth.init_auth(["k"])
    assert "No API keys configured" not in caplog.text
    auth.init_auth([])  # reset shared module state


# --- LLM proxy /requests is not reachable through the public app (main.py) ---

async def test_llm_requests_path_blocked():
    from stack.main import app
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        resp = await c.get("/api/v1/llm/requests")
    assert resp.status_code == 404


# --- SSRF: scheme/port allow-listing in the web-scrape resolver (music.py) ---

def _fake_getaddrinfo(addr):
    def _inner(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (addr, port))]
    return _inner


async def test_resolve_url_http_public(monkeypatch):
    from stack.server.api import music
    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo("93.184.216.34"))
    is_private, ip, port = await music._resolve_url("http://example.com/lyrics")
    assert is_private is False
    assert ip == "93.184.216.34"
    assert port == 80


async def test_resolve_url_https_default_port(monkeypatch):
    from stack.server.api import music
    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo("93.184.216.34"))
    is_private, ip, port = await music._resolve_url("https://example.com")
    assert is_private is False
    assert port == 443


async def test_resolve_url_blocks_nonweb_port():
    from stack.server.api import music
    # Explicit non-default port must be rejected before any DNS resolution.
    is_private, ip, port = await music._resolve_url("http://example.com:6379/")
    assert is_private is True
    assert ip is None


async def test_resolve_url_blocks_https_on_port_80():
    from stack.server.api import music
    is_private, _ip, _port = await music._resolve_url("https://example.com:80/")
    assert is_private is True


async def test_resolve_url_blocks_bad_scheme():
    from stack.server.api import music
    is_private, _ip, _port = await music._resolve_url("ftp://example.com/x")
    assert is_private is True


async def test_resolve_url_blocks_localhost():
    from stack.server.api import music
    is_private, _ip, _port = await music._resolve_url("http://localhost/x")
    assert is_private is True


async def test_resolve_url_blocks_private_ip(monkeypatch):
    from stack.server.api import music
    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo("10.0.0.5"))
    is_private, ip, _port = await music._resolve_url("http://internal.example.com/")
    assert is_private is True
    assert ip is None


async def test_resolve_url_blocks_unspecified_address(monkeypatch):
    from stack.server.api import music
    # 0.0.0.0 is not in any RFC1918 range but routes to loopback on Linux.
    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo("0.0.0.0"))
    is_private, ip, _port = await music._resolve_url("http://sneaky.example.com/")
    assert is_private is True
    assert ip is None


async def test_resolve_url_blocks_ipv4_mapped_loopback(monkeypatch):
    from stack.server.api import music
    # IPv4-mapped IPv6 form of 127.0.0.1 must also be blocked.
    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo("::ffff:127.0.0.1"))
    is_private, ip, _port = await music._resolve_url("http://sneaky.example.com/")
    assert is_private is True


async def test_web_scrape_blocks_private(monkeypatch):
    from stack.server.api import music
    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo("127.0.0.1"))
    out = await music._tool_web_scrape("http://localhost/")
    assert "private/internal network" in out


# --- Sample upload extension allowlist (music.py) ---

async def test_upload_sample_rejects_bad_extension(tmp_path, monkeypatch):
    from stack.server.api import music
    monkeypatch.setattr(music, "_SAMPLES_DIR", tmp_path / "samples")
    upload = UploadFile(io.BytesIO(b"<html>not audio</html>"), filename="evil.html")
    with pytest.raises(HTTPException) as exc:
        await music.upload_sample(name="x", audio=upload)
    assert exc.value.status_code == 400
    # Nothing was written to the samples dir.
    assert list((tmp_path / "samples").glob("*")) == []


async def test_upload_sample_rejects_oversized(tmp_path, monkeypatch):
    from stack.server.api import music
    monkeypatch.setattr(music, "_SAMPLES_DIR", tmp_path / "samples")
    monkeypatch.setattr(music, "MAX_AUDIO_SIZE", 10)
    upload = UploadFile(io.BytesIO(b"x" * 50), filename="big.mp3")
    with pytest.raises(HTTPException) as exc:
        await music.upload_sample(name="x", audio=upload)
    assert exc.value.status_code == 413
    assert list((tmp_path / "samples").glob("*")) == []


# --- Endpoint-level containment wiring (music_api serves a DB-sourced path) ---

async def test_music_api_audio_rejects_traversal_path(monkeypatch):
    from stack.server.api import music_api

    class _Gen:
        audio_path = "/etc/passwd"

    class _DB:
        async def get_music_generation(self, gen_id):
            return _Gen()

    monkeypatch.setattr(music_api, "_db", _DB())
    with pytest.raises(HTTPException) as exc:
        await music_api.get_generation_audio("anything", output_format="mp3")
    # assert_within rejects the out-of-tree path before any file is served.
    assert exc.value.status_code == 404
