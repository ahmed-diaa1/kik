"""المزود المستضيف: OpenRouter أولًا وTogether بديل، والعنوان والمعرّف من الإعدادات."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from kik import providers
from kik.config import ConfigError, load_settings
from kik.providers import (
    base_url_of,
    build_model,
    describe,
    format_price,
    missing_key,
    price_of,
    provider_available,
    provider_of,
)

MUSE = "openrouter:meta/muse-spark-open"


@pytest.fixture(autouse=True)
def _clean_keys(monkeypatch):
    for name in ("OPENROUTER_API_KEY", "TOGETHER_API_KEY", "OPENROUTER_BASE_URL", "TOGETHER_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    yield


def test_provider_of_reads_prefix():
    assert provider_of(MUSE) == "openrouter"
    assert provider_of("together:meta/muse-spark-open") == "together"


def test_default_base_urls_are_the_published_ones():
    assert base_url_of("openrouter") == "https://openrouter.ai/api/v1"
    assert base_url_of("together") == "https://api.together.xyz/v1"


def test_base_url_comes_from_env(monkeypatch):
    monkeypatch.setenv("OPENROUTER_BASE_URL", "https://proxy.example.com/v1")
    assert base_url_of("openrouter") == "https://proxy.example.com/v1"


def test_missing_key_message_names_the_variable_and_where_to_get_it():
    problem = missing_key(MUSE)
    assert problem and "OPENROUTER_API_KEY" in problem
    assert "openrouter.ai/settings/keys" in problem


def test_provider_not_available_without_key():
    assert provider_available(MUSE) is False


def test_provider_available_with_key(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    assert provider_available(MUSE) is True


def test_build_model_without_key_raises_config_error():
    with pytest.raises(ConfigError) as caught:
        build_model(MUSE)
    assert "OPENROUTER_API_KEY" in str(caught.value)


def test_build_model_uses_configured_base_url(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_BASE_URL", "https://proxy.example.com/v1")
    model = build_model(MUSE)
    assert model.model_name == "meta/muse-spark-open"
    assert "proxy.example.com" in str(model.client.base_url)


def test_build_model_default_base_url(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    model = build_model(MUSE)
    assert "openrouter.ai" in str(model.client.base_url)


def test_together_builds_on_its_own_base_url(monkeypatch):
    monkeypatch.setenv("TOGETHER_API_KEY", "test-key")
    model = build_model("together:meta/muse-spark-open")
    assert "together.xyz" in str(model.client.base_url)


def test_base_urls_argument_wins_over_env(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    model = build_model(MUSE, base_urls={"openrouter": "https://from-settings.example/v1"})
    assert "from-settings.example" in str(model.client.base_url)


def test_model_id_is_not_hardcoded(monkeypatch):
    """المعرّف نفسه من الإعدادات: أي موديل عند المزود يشتغل بنفس الكود."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    model = build_model("openrouter:meta/some-other-model")
    assert model.model_name == "meta/some-other-model"


def test_price_of_known_model():
    assert price_of("meta/muse-spark-open") == (1.25, 4.25, 0.15)
    assert price_of(MUSE) == (1.25, 4.25, 0.15)


def test_price_of_unknown_model_is_none():
    assert price_of("openai:gpt-4o-mini") is None


def test_format_price_reads_like_a_price_line():
    line = format_price(MUSE)
    assert "1.25" in line and "4.25" in line and "مليون" in line


def test_describe_includes_price_for_known_model():
    assert "1.25" in describe(MUSE)


def test_stub_still_builds_without_keys():
    from pydantic_ai.models.function import FunctionModel

    assert isinstance(build_model("stub"), FunctionModel)


def test_env_example_ships_the_new_provider_without_a_key():
    root = Path(__file__).resolve().parents[1]
    text = (root / ".env.example").read_text(encoding="utf-8")
    assert "OPENROUTER_API_KEY=" in text
    assert "TOGETHER_API_KEY=" in text
    assert "AGENT_MODEL=openrouter:meta/muse-spark-open" in text
    for line in text.splitlines():
        if line.startswith(("OPENROUTER_API_KEY=", "TOGETHER_API_KEY=")):
            assert line.strip().endswith("="), "المفتاح لازم يفضل فاضي في الملف اللي بيتوزع"


def test_setup_offers_the_hosted_provider():
    from kik.setup_cmd import MODEL_CHOICES

    keys = [choice[0] for choice in MODEL_CHOICES]
    assert "openrouter" in keys
    openrouter = next(choice for choice in MODEL_CHOICES if choice[0] == "openrouter")
    assert openrouter[3] == "openrouter:meta/muse-spark-open"
    assert openrouter[2] == "OPENROUTER_API_KEY"


def test_routes_file_mentions_both_hosts():
    root = Path(__file__).resolve().parents[1]
    data = json.loads((root / "routes.json").read_text(encoding="utf-8"))
    examples = data["_أمثلة"]
    assert examples["openrouter"].startswith("openrouter:")
    assert examples["together"].startswith("together:")


def test_agent_model_from_env_loads(monkeypatch, tmp_path):
    monkeypatch.setenv("AD_AGENT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENT_MODEL", MUSE)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("OWNER_TELEGRAM_ID", "123456789")
    settings = load_settings(load_env=False)
    assert settings.model == MUSE
    assert provider_of(settings.model) == "openrouter"
