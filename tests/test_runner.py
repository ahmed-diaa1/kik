"""اختبارات تنفيذ الدور: التبديل، تسجيل مين رد، ونقل التاريخ بين الموديلات."""
from __future__ import annotations

import pytest

from kik.router import Router, RouterError
from kik.runner import run_turn


class FakeUsage:
    input_tokens = 11
    output_tokens = 7


class FakeResult:
    def __init__(self, output, messages=None):
        self.output = output
        self._messages = messages if messages is not None else [f"msg-for-{output}"]
        self.usage = FakeUsage()

    def all_messages(self):
        return list(self._messages)


class FakeAgent:
    """وكيل وهمي بيسجل كل نداء، وبيرد حسب اسم الموديل."""

    def __init__(self, fail_models=(), answer="رد تمام"):
        self.fail_models = set(fail_models)
        self.answer = answer
        self.calls: list[dict] = []

    def run_sync(self, prompt, deps=None, message_history=None, model=None):
        self.calls.append(
            {
                "prompt": prompt,
                "history": list(message_history or []),
                "model": model,
                "chat_id": getattr(deps, "chat_id", None),
            }
        )
        if model in self.fail_models:
            raise RuntimeError(f"429 rate limit من {model}")
        return FakeResult(self.answer)


def _router(settings, routes, available=None):
    return Router(
        settings,
        routes=routes,
        available=available or (lambda name: True),
        builder=lambda name: name,
        enabled=True,
    )


ROUTES = {
    "writing": {"model": "anthropic:claude", "fallback": ["google:gemini", "deepseek:chat"]},
    "general": {"model": "google:gemini", "fallback": ["deepseek:chat"]},
    "long": {"model": "google:gemini", "fallback": []},
    "code": {"model": "deepseek:chat", "fallback": ["google:gemini"]},
}


def test_first_model_answers(settings):
    from kik.agent_factory import build_deps

    deps = build_deps(settings, with_scheduler=False)
    agent = FakeAgent()
    result = run_turn(agent, deps, _router(settings, ROUTES), "chat1", "إزيك يا كيك")

    assert result.route == "general"
    assert result.model == "google:gemini"
    assert not result.fallback_used
    assert len(agent.calls) == 1
    assert result.usage.startswith("in=11")

    turns = deps.db.recent_turns()
    assert len(turns) == 1 and turns[0]["model"] == "google:gemini" and turns[0]["ok"] == 1


def test_fallback_when_primary_fails(settings):
    from kik.agent_factory import build_deps

    deps = build_deps(settings, with_scheduler=False)
    agent = FakeAgent(fail_models={"anthropic:claude"})
    result = run_turn(agent, deps, _router(settings, ROUTES), "chat1", "اكتبلي تقرير")

    assert result.route == "writing"
    assert result.model == "google:gemini"
    assert result.fallback_used
    assert [a.ok for a in result.attempts] == [False, True]
    assert "429" in result.attempts[0].error

    turns = deps.db.recent_turns()
    assert len(turns) == 2
    assert {row["model"] for row in turns} == {"anthropic:claude", "google:gemini"}
    assert [row["ok"] for row in turns] == [1, 0]  # الأحدث الأول


def test_history_is_shared_across_models(settings):
    from kik.agent_factory import build_deps

    deps = build_deps(settings, with_scheduler=False)
    agent = FakeAgent(fail_models={"anthropic:claude"})
    history = [{"role": "user", "content": "الكلام اللي فات"}]

    run_turn(agent, deps, _router(settings, ROUTES), "chat1", "اكتبلي تقرير", history=history)

    assert len(agent.calls) == 2
    assert agent.calls[0]["history"] == agent.calls[1]["history"] == history
    assert agent.calls[0]["model"] == "anthropic:claude"
    assert agent.calls[1]["model"] == "google:gemini"


def test_all_models_fail_raises_and_logs(settings):
    from kik.agent_factory import build_deps

    deps = build_deps(settings, with_scheduler=False)
    agent = FakeAgent(fail_models={"anthropic:claude", "google:gemini", "deepseek:chat"})

    with pytest.raises(RouterError) as caught:
        run_turn(agent, deps, _router(settings, ROUTES), "chat1", "اكتبلي تقرير")

    assert "كل الموديلات وقعت" in str(caught.value)
    turns = deps.db.recent_turns()
    assert turns and turns[0]["ok"] == 0
    assert turns[0]["model"] == ""


def test_build_failure_is_skipped(settings):
    from kik.agent_factory import build_deps

    deps = build_deps(settings, with_scheduler=False)
    agent = FakeAgent()

    def builder(name):
        if name == "anthropic:claude":
            raise RuntimeError("المفتاح بايظ")
        return name

    router = Router(
        settings, routes=ROUTES, available=lambda name: True, builder=builder, enabled=True
    )
    result = run_turn(agent, deps, router, "chat1", "اكتبلي تقرير")
    assert result.model == "google:gemini"
    assert "بناء الموديل فشل" in result.attempts[0].error


def test_forced_route_prefix(settings):
    from kik.agent_factory import build_deps

    deps = build_deps(settings, with_scheduler=False)
    agent = FakeAgent()
    result = run_turn(agent, deps, _router(settings, ROUTES), "chat1", "#code راجع السكريبت")

    assert result.route == "code"
    assert result.model == "deepseek:chat"
    assert agent.calls[0]["prompt"] == "راجع السكريبت"


def test_chat_id_reaches_deps(settings):
    from kik.agent_factory import build_deps

    deps = build_deps(settings, with_scheduler=False)
    agent = FakeAgent()
    run_turn(agent, deps, _router(settings, ROUTES), "chat-42", "أهلاً")
    assert agent.calls[0]["chat_id"] == "chat-42"


def test_messages_returned_for_history(settings):
    from kik.agent_factory import build_deps

    deps = build_deps(settings, with_scheduler=False)
    result = run_turn(FakeAgent(), deps, _router(settings, ROUTES), "c", "أهلاً")
    assert result.messages == ["msg-for-رد تمام"]


def test_unavailable_providers_are_skipped(settings):
    from kik.agent_factory import build_deps

    deps = build_deps(settings, with_scheduler=False)
    agent = FakeAgent()
    router = _router(settings, ROUTES, available=lambda name: name != "anthropic:claude")
    result = run_turn(agent, deps, router, "c", "اكتبلي تقرير")
    assert result.model == "google:gemini"
    assert len(agent.calls) == 1
