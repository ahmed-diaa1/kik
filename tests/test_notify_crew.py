"""الإرسال لتليجرام، والفريق بأدوار (باحث ← كاتب ← مراجع)."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

from kik.crew import DEFAULT_ROLES, Role, run_crew
from kik.notify import send_telegram


def ready(settings):
    return replace(settings, telegram_token="123456:TESTTOKEN", owner_ids=("42",))


class FakeResponse:
    def __init__(self, status_code: int, payload=None):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = str(payload)

    def json(self):
        return self._payload


def test_notify_without_token(settings):
    ok, message = send_telegram(replace(settings, telegram_token=""), "أهلاً")
    assert ok is False and "TELEGRAM_BOT_TOKEN" in message


def test_notify_without_owner(settings):
    ok, message = send_telegram(replace(ready(settings), owner_ids=()), "أهلاً")
    assert ok is False and "OWNER_TELEGRAM_ID" in message


def test_notify_empty_text(settings):
    ok, message = send_telegram(ready(settings), "   ")
    assert ok is False and "فاضية" in message


def test_notify_success(settings):
    calls = []

    def poster(url, json=None, timeout=None):
        calls.append((url, json))
        return FakeResponse(200, {"ok": True})

    ok, message = send_telegram(ready(settings), "تذكير: محاضرة", poster=poster)
    assert ok is True and message == "اتبعتت."
    assert calls and "api.telegram.org" in calls[0][0]
    assert calls[0][1]["chat_id"] and calls[0][1]["text"] == "تذكير: محاضرة"


def test_notify_403_explains_blocked_bot(settings):
    ok, message = send_telegram(
        ready(settings), "أهلاً", poster=lambda *a, **k: FakeResponse(403, {"description": "bot was blocked by the user"})
    )
    assert ok is False and "مفتحش محادثة" in message


def test_notify_network_error_is_reported(settings):
    def boom(*args, **kwargs):
        raise OSError("no route to host")

    ok, message = send_telegram(ready(settings), "أهلاً", poster=boom)
    assert ok is False and "OSError" in message


def test_crew_runs_three_roles_in_order(settings):
    seen = []

    class FakeAgent:
        def __init__(self, name):
            self.name = name

        def run_sync(self, prompt, deps=None):
            seen.append((self.name, prompt))
            return SimpleNamespace(output=f"شغل {self.name}")

    result = run_crew(settings, "اشرح SOC", deps=object(), build_agent=lambda role: FakeAgent(role.name))
    assert [name for name, _ in result.steps] == ["باحث", "كاتب", "مراجع"]
    assert result.final == "شغل مراجع"
    # كل دور بيشوف شغل اللي قبله
    assert "شغل باحث" in seen[1][1]
    assert "شغل كاتب" in seen[2][1]


def test_crew_accepts_custom_roles(settings):
    class FakeAgent:
        def run_sync(self, prompt, deps=None):
            return SimpleNamespace(output="تمام")

    roles = (Role(name="واحد", title="أول", instructions="أول"), Role(name="اتنين", title="تاني", instructions="تاني"))
    result = run_crew(settings, "مهمة", deps=object(), roles=roles, build_agent=lambda role: FakeAgent())
    assert len(result.steps) == 2 and result.final == "تمام"


def test_default_roles_are_research_write_review():
    names = [role.name for role in DEFAULT_ROLES]
    assert names == ["باحث", "كاتب", "مراجع"]
    assert DEFAULT_ROLES[0].tools == "research"
    assert all(role.instructions for role in DEFAULT_ROLES)


def test_crew_format_lists_steps(settings):
    class FakeAgent:
        def run_sync(self, prompt, deps=None):
            return SimpleNamespace(output="نص")

    result = run_crew(settings, "مهمة", deps=object(), build_agent=lambda role: FakeAgent())
    text = result.format()
    assert "المهمة: مهمة" in text and "== باحث ==" in text


def test_notify_tool_registered(settings):
    from kik.agent_factory import build_deps
    from kik.tools.notify_tools import register_notify_tools

    captured = {}

    class FakeAgent:
        def tool(self, func):
            captured[func.__name__] = func
            return func

    register_notify_tools(FakeAgent())
    assert "notify_owner" in captured
    deps = build_deps(ready(settings), with_scheduler=False)
    ctx = SimpleNamespace(deps=deps)
    out = captured["notify_owner"](ctx, "أهلاً")
    assert "مش اتبعتت" in out or "اتبعتت" in out
