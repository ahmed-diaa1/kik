from __future__ import annotations

import pytest

from kik.config import ConfigError, load_settings
from kik.providers import build_model, describe, missing_key, provider_of


def test_provider_of():
    assert provider_of("google:gemini-flash-latest") == "google"
    assert provider_of("openai:gpt-4o-mini") == "openai"
    assert provider_of("anthropic:claude-sonnet-4-5") == "anthropic"
    assert provider_of("ollama:qwen2.5:7b") == "ollama"
    assert provider_of("stub") == "stub"


def test_missing_key_message_mentions_env_var(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    problem = missing_key("google:gemini-flash-latest")
    assert problem and "GEMINI_API_KEY" in problem


def test_missing_key_none_for_stub_and_ollama():
    assert missing_key("stub") is None
    assert missing_key("ollama:qwen2.5:7b") is None


def test_unknown_provider_is_explained():
    with pytest.raises(ConfigError) as caught:
        build_model("gpt-4o-mini")
    assert "google:" in str(caught.value)


def test_build_stub_model():
    from pydantic_ai.models.function import FunctionModel

    assert isinstance(build_model("stub"), FunctionModel)


def test_build_real_model_without_key_raises():
    with pytest.raises(ConfigError):
        build_model("openai:gpt-4o-mini")


def test_describe():
    assert "stub" in describe("stub")


def test_settings_defaults(settings):
    assert settings.model == "stub"
    assert settings.owner_ids == (123456789,)
    assert settings.timezone == "Africa/Cairo"
    assert settings.data_dir.exists()


def test_require_telegram_raises(settings):
    with pytest.raises(ConfigError):
        settings.require_telegram()


def test_env_ids_parsing(tmp_path, monkeypatch):
    monkeypatch.setenv("AD_AGENT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OWNER_TELEGRAM_ID", "111, 222;333")
    loaded = load_settings(load_env=False)
    assert loaded.owner_ids == (111, 222, 333)
