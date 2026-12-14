from __future__ import annotations

from pathlib import Path

from kik.db import Database


def test_self_note_writes_section(call_tool, settings):
    text = call_tool("self_note", section="lessons", text="الاختبار قبل الشغل")
    assert "اتكتب" in text
    body = (settings.self_dir / "model.md").read_text(encoding="utf-8")
    assert "الاختبار قبل الشغل" in body


def test_self_note_rejects_unknown_section(call_tool):
    text = call_tool("self_note", section="mood", text="حاجة")
    assert "مش قادر" in text and "strengths" in text


def test_read_self_model(call_tool):
    call_tool("self_note", section="strengths", text="سريع في الملفات")
    text = call_tool("read_self_model")
    assert "سريع في الملفات" in text


def test_promise_and_list(call_tool, settings):
    created = call_tool("promise", text="أراجع أرقامي", due="+2h", why="مراجعة")
    assert "اتسجل وعد" in created
    listing = call_tool("promises_list", status="open")
    assert "أراجع أرقامي" in listing

    db = Database(settings.db_path)
    db.init()
    assert len(db.list_promises()) == 1


def test_promise_bad_due(call_tool):
    text = call_tool("promise", text="حاجة", due="بكرة الصبح")
    assert "مش هينفع" in text


def test_promise_done_and_drop(call_tool, settings):
    call_tool("promise", text="واحد", due="+1h")
    call_tool("promise", text="اتنين", due="+1h")

    db = Database(settings.db_path)
    db.init()
    rows = db.list_promises()
    assert len(rows) == 2

    done = call_tool("promise_done", promise_id=rows[0]["id"])
    assert "اتنفذ" in done

    drop = call_tool("promise_drop", promise_id=rows[1]["id"], reason="مش هقدر أعملها")
    assert "اتلغى" in drop
    failures = (settings.self_dir / "model.md").read_text(encoding="utf-8")
    assert "مش هقدر أعملها" in failures


def test_promise_drop_requires_reason(call_tool, settings):
    call_tool("promise", text="حاجة", due="+1h")
    db = Database(settings.db_path)
    db.init()
    promise_id = db.list_promises()[0]["id"]
    text = call_tool("promise_drop", promise_id=promise_id, reason="لأ")
    assert "سبب" in text
    assert db.get_promise(promise_id)["status"] == "open"


def test_save_weekly_review_creates_file_and_idea(call_tool, settings):
    text = call_tool(
        "save_weekly_review",
        what_worked="الاختبارات",
        what_didnt="التوثيق",
        one_change="أكتب توثيق لكل أداة",
    )
    assert "المراجعة اتحفظت" in text
    files = list((settings.self_dir / "reviews").glob("*.md"))
    assert len(files) == 1
    assert "أكتب توثيق لكل أداة" in files[0].read_text(encoding="utf-8")

    db = Database(settings.db_path)
    db.init()
    ideas = [row for row in db.list_proposals() if row["status"] == "idea"]
    assert ideas and "توثيق" in ideas[0]["reason"]


def test_weekly_review_requires_change(call_tool):
    text = call_tool("save_weekly_review", what_worked="a", what_didnt="b", one_change="  ")
    assert "تغيير واحد" in text


def test_my_stats(call_tool):
    text = call_tool("my_stats")
    assert "وعود" in text and "ملاحظات الذاكرة" in text


def test_identity_is_protected_from_self_edit():
    from kik.selfdev.protected import check_editable

    assert check_editable("prompts/identity.md") is not None
    assert check_editable("src/kik/tools/self_tools.py") is not None
    assert check_editable("src/kik/self_model.py") is not None
    assert check_editable("src/kik/promises.py") is not None
    # لسه يقدر يعدّل أدوات محلية
    assert check_editable("src/kik/tools/files.py") is None
