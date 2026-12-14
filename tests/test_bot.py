from __future__ import annotations

import pytest

from kik.config import ConfigError
from kik.telegram_bot import chunks, run_bot


def test_chunks_short():
    assert chunks("مرحبا") == ["مرحبا"]


def test_chunks_long():
    text = "ا" * 9000
    parts = chunks(text, size=3800)
    assert len(parts) == 3
    assert "".join(parts) == text


def test_chunks_empty():
    assert chunks("") == ["(رد فاضي)"]


def test_run_bot_requires_token(settings):
    with pytest.raises(ConfigError):
        run_bot(settings)


def test_module_imports():
    import kik.telegram_bot as module

    assert hasattr(module, "run_bot")
