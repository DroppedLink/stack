import os
import logging
from pathlib import Path

from stack.config import load_config, StackConfig
from stack.core.logging import setup_logging


def test_load_defaults_when_no_file(tmp_path):
    cfg = load_config(tmp_path / "nonexistent.yaml")
    assert isinstance(cfg, StackConfig)
    assert cfg.server.port == 8080
    assert cfg.memory.system_reserved_gb == 8.0
    assert cfg.model_defaults.priority == 5


def test_load_from_yaml(tmp_path):
    yaml_file = tmp_path / "config.yaml"
    yaml_file.write_text(
        """
server:
  host: "127.0.0.1"
  port: 9090
memory:
  system_reserved_gb: 12
  stack_overhead_gb: 3
registry:
  watched_paths:
    - /tmp/models
models:
  defaults:
    backend: llamacpp
    priority: 3
  overrides:
    my-model:
      backend: vllm
      priority: 1
      max_context: 8192
"""
    )
    cfg = load_config(yaml_file)
    assert cfg.server.host == "127.0.0.1"
    assert cfg.server.port == 9090
    assert cfg.memory.system_reserved_gb == 12
    assert cfg.memory.stack_overhead_gb == 3
    assert cfg.registry.watched_paths == ["/tmp/models"]
    assert cfg.model_defaults.backend == "llamacpp"
    assert cfg.model_defaults.priority == 3
    assert "my-model" in cfg.model_overrides
    assert cfg.model_overrides["my-model"].max_context == 8192


def test_log_level_from_env(monkeypatch):
    monkeypatch.setenv("STACK_LOG_LEVEL", "DEBUG")
    setup_logging()
    root = logging.getLogger()
    assert root.level == logging.DEBUG


def test_log_level_defaults_to_info():
    # Ensure env var is not set
    os.environ.pop("STACK_LOG_LEVEL", None)
    setup_logging()
    root = logging.getLogger()
    assert root.level == logging.INFO


def test_api_keys_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("STACK_API_KEYS", "key-one,key-two")
    cfg = load_config(tmp_path / "nonexistent.yaml")
    assert cfg.api_keys == ["key-one", "key-two"]


def test_api_keys_from_yaml_fallback(tmp_path):
    yaml_file = tmp_path / "config.yaml"
    yaml_file.write_text("api_keys:\n  - yaml-key\n")
    cfg = load_config(yaml_file)
    assert cfg.api_keys == ["yaml-key"]


def test_api_keys_env_overrides_yaml(monkeypatch, tmp_path):
    monkeypatch.setenv("STACK_API_KEYS", "env-key")
    yaml_file = tmp_path / "config.yaml"
    yaml_file.write_text("api_keys:\n  - yaml-key\n")
    cfg = load_config(yaml_file)
    assert cfg.api_keys == ["env-key"]
