"""المتابعة: سؤال، إعادة واحدة، وقفل لما الرد يوصل."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

from kik.db import Database
from kik.followups import ask_owner, close_on_reply, due_reasks, format_open, reask_text


def ready(settings):
    return replace(settings, telegram_token="123456:TESTTOKEN", owner_ids=("42",))


def test_ask_owner_records_and_sends(settings):
    db = Database(settings.db_path)
    db.init()
    sent = {}

    import kik.followups as followups

    original = followups.send_telegram
    followups.send_telegram = lambda s, text: (sent.setdefault("text", text), (True, "اتبعتت."))[1]
    try:
        ok, message = ask_owner(ready(settings), db, "هتعمل اللاب النهاردة؟", minutes=30)
    finally:
        followups.send_telegram = original
    assert ok is True
    assert sent["text"] == "هتعمل اللاب النهاردة؟"
    assert db.open_followups("42")


def test_empty_question_rejected(settings):
    db = Database(settings.db_path)
    ok, message = ask_owner(ready(settings), db, "   ", send=False)
    assert ok is False and "فاضي" in message


def test_not_due_yet(settings):
    db = Database(settings.db_path)
    db.init()
    ask_owner(ready(settings), db, "سؤال", minutes=120, send=False)
    assert due_reasks(db, ready(settings)) == []


def test_due_after_time_passes(settings):
    db = Database(settings.db_path)
    db.init()
    ask_owner(ready(settings), db, "سؤال", minutes=5, send=False)
    # نقدّم الساعة بتاعة الجهاز مش ممكن، فبنعدّل الـdue في الداتابيز
    with db._connect() as conn:
        conn.execute("UPDATE followups SET due_at='2000-01-01T00:00:00'")
    due = due_reasks(db, ready(settings))
    assert len(due) == 1 and due[0]["question"] == "سؤال"


def test_close_on_reply_closes_open(settings):
    db = Database(settings.db_path)
    db.init()
    ask_owner(ready(settings), db, "سؤال", minutes=5, send=False)
    assert close_on_reply(db, "42") == 1
    assert db.open_followups("42") == []
    assert close_on_reply(db, "42") == 0


def test_reask_text_names_the_question():
    text = reask_text("هتعمل اللاب؟")
    assert "هتعمل اللاب؟" in text and "لسه مستني" in text


def test_format_open_empty(settings):
    db = Database(settings.db_path)
    db.init()
    assert "مفيش متابعات" in format_open(db, "42")


def test_followup_tool_registered(settings):
    from kik.agent_factory import build_deps
    from kik.tools.followup_tools import register_followup_tools

    captured = {}

    class FakeAgent:
        def tool(self, func):
            captured[func.__name__] = func
            return func

    register_followup_tools(FakeAgent())
    deps = build_deps(ready(settings), with_scheduler=False)
    out = captured["ask_owner_and_wait"](SimpleNamespace(deps=deps), "سؤال مهم", 60)
    assert isinstance(out, str) and out
