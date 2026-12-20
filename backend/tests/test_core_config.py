import os

import pytest
from judgment_agent.core.config import (
    ConfigError,
    load_config,
    load_env_file,
    resolve_secret_ref,
)


def test_dsn_env_vars_do_not_break_config(monkeypatch):
    monkeypatch.setenv("JUDGMENT_DATABASE_DSN", "postgresql+psycopg://u:p@h/db")
    monkeypatch.setenv("JUDGMENT_BUSINESS_DSN", "postgresql+psycopg://u:p@h/db")
    assert load_config().queue.max_concurrent_units == 4


def test_load_env_file_keeps_existing_env(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("# comment\nJUDGMENT_TEST_A='from-file'\nJUDGMENT_TEST_B=file\n",
                        encoding="utf-8")
    monkeypatch.setenv("JUDGMENT_TEST_B", "from-env")
    monkeypatch.delenv("JUDGMENT_TEST_A", raising=False)
    try:
        load_env_file(env_file)
        assert os.environ["JUDGMENT_TEST_A"] == "from-file"
        assert os.environ["JUDGMENT_TEST_B"] == "from-env"
    finally:
        os.environ.pop("JUDGMENT_TEST_A", None)


def test_defaults_from_yaml():
    cfg = load_config()
    assert cfg.queue.max_concurrent_units == 4
    assert cfg.queue.lease_seconds == 30
    assert cfg.mcp.timeout_seconds == 60.0
    assert cfg.features.allow_real_model is False


def test_env_override(monkeypatch):
    monkeypatch.setenv("JUDGMENT_QUEUE__MAX_CONCURRENT_UNITS", "2")
    assert load_config().queue.max_concurrent_units == 2


def test_secret_ref(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    assert resolve_secret_ref("env:DEEPSEEK_API_KEY") == "k"


def test_secret_ref_missing(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(ConfigError):
        resolve_secret_ref("env:DEEPSEEK_API_KEY")
