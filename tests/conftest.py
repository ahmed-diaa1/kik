from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from kik.config import load_settings  # noqa: E402


@pytest.fixture(autouse=True)
def _online_by_default(monkeypatch):
    """الفحص بيقول "فيه نت" من غير ما يفتح سوكيت حقيقي."""
    from kik.offline import reset_cache

    monkeypatch.setattr("kik.offline._probe", lambda timeout=0.6: True)
    reset_cache()
    yield
    reset_cache()


@pytest.fixture(autouse=True)
def _no_embeddings_by_default(monkeypatch):
    """الاختبارات مش بتنزّل موديلات ولا بتضرب نت."""
    monkeypatch.setenv("KIK_NO_EMBEDDINGS", "1")


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("AD_AGENT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENT_MODEL", "stub")
    monkeypatch.setenv("ALLOW_WEB", "false")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("OWNER_TELEGRAM_ID", "123456789")
    monkeypatch.setenv("TIMEZONE", "Africa/Cairo")
    for key in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    loaded = load_settings(load_env=False)
    loaded.ensure_dirs()
    return loaded


@pytest.fixture
def call_tool(settings):
    """بينادي أداة واحدة على وكيل حقيقي ويرجع نص نتيجتها."""
    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        TextPart,
        ToolCallPart,
        ToolReturnPart,
    )
    from pydantic_ai.models.function import FunctionModel

    from kik.agent_factory import build_agent, build_deps

    def _call(
        name: str,
        with_scheduler: bool = False,
        allow_web: bool | None = None,
        google=None,
        images=None,
        overrides: dict | None = None,
        **arguments,
    ) -> str:
        active = settings if allow_web is None else replace(settings, allow_web=allow_web)
        if overrides:
            active = replace(active, **overrides)

        def script(messages, info):
            returns = [
                part
                for message in messages
                if isinstance(message, ModelRequest)
                for part in message.parts
                if isinstance(part, ToolReturnPart)
            ]
            if returns:
                return ModelResponse(parts=[TextPart(str(returns[0].content))])
            return ModelResponse(parts=[ToolCallPart(name, arguments, tool_call_id="t1")])

        deps = build_deps(
            active, with_scheduler=with_scheduler, google=google, images=images
        )
        if with_scheduler and deps.scheduler:
            deps.scheduler.start()
        try:
            agent = build_agent(active, model=FunctionModel(script))
            result = agent.run_sync("اختبر الأداة", deps=replace(deps, chat_id="test"))
            return str(result.output)
        finally:
            if deps.scheduler:
                deps.scheduler.shutdown()

    return _call
