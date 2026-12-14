"""الرجوع: تعديلات الكيك نفسه بترجع، واللي اتبعت برّه لأ."""
from __future__ import annotations

import pytest

from kik.undo import (
    NOT_UNDOABLE,
    UNDOABLE,
    UndoLog,
    format_log,
    log,
    record_book,
    record_file_delete,
    record_file_write,
    undo_last,
)


@pytest.fixture
def shelf(tmp_path):
    return UndoLog(tmp_path / "undo.sqlite")


def test_record_and_last(shelf):
    action_id = shelf.record("file_write", "/tmp/x.txt", "قديم")
    last = shelf.last()
    assert last is not None and last.id == action_id


def test_unknown_kind_rejected(shelf):
    with pytest.raises(ValueError):
        shelf.record("email", "someone")


def test_undo_new_file_removes_it(settings, tmp_path):
    target = tmp_path / "notes.txt"
    record_file_write(settings, target, "محتوى")
    target.write_text("محتوى", encoding="utf-8")
    ok, message = undo_last(settings)
    assert ok is True
    assert not target.exists()
    assert "شلت الملف" in message


def test_undo_overwrite_restores_old(settings, tmp_path):
    target = tmp_path / "notes.txt"
    target.write_text("النسخة القديمة", encoding="utf-8")
    record_file_write(settings, target, "النسخة الجديدة")
    target.write_text("النسخة الجديدة", encoding="utf-8")
    ok, _ = undo_last(settings)
    assert ok is True
    assert target.read_text(encoding="utf-8") == "النسخة القديمة"


def test_undo_delete_restores_content(settings, tmp_path):
    target = tmp_path / "gone.txt"
    target.write_text("كلام مهم", encoding="utf-8")
    record_file_delete(settings, target)
    target.unlink()
    ok, message = undo_last(settings)
    assert ok is True
    assert target.read_text(encoding="utf-8") == "كلام مهم"
    assert "رجّعت" in message


def test_undo_book_entry(settings):
    from kik.ledger_book import book

    shelf_book = book(settings)
    entry_id = shelf_book.add("sale", "فراخ", amount=100)
    record_book(settings, entry_id)
    ok, message = undo_last(settings)
    assert ok is True and "دفتر الشغل" in message
    assert shelf_book.totals()["revenue"] == 0


def test_nothing_to_undo(settings):
    ok, message = undo_last(settings)
    assert ok is False and "مفيش حاجة" in message


def test_undo_is_one_step_at_a_time(settings, tmp_path):
    first = tmp_path / "a.txt"
    second = tmp_path / "b.txt"
    for target in (first, second):
        record_file_write(settings, target, "x")
        target.write_text("x", encoding="utf-8")
    undo_last(settings)
    assert not second.exists() and first.exists()
    undo_last(settings)
    assert not first.exists()


def test_format_log_lists_actions(settings, tmp_path):
    record_file_write(settings, tmp_path / "c.txt", "x")
    text = format_log(settings)
    assert "c.txt" in text


def test_external_sends_are_not_undoable():
    for kind in ("message", "email", "publish", "upload", "payment"):
        assert kind in NOT_UNDOABLE
        assert kind not in UNDOABLE


def test_tools(settings, call_tool, tmp_path):
    target = settings.workspace_dir / "note.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    record_file_write(settings, target, "محتوى")
    target.write_text("محتوى", encoding="utf-8")
    assert "note.txt" in call_tool("undo_history")
    assert "شلت الملف" in call_tool("undo_last_action")


def test_cli_undo(settings, capsys, tmp_path):
    from kik.cli import cmd_undo

    target = tmp_path / "d.txt"
    record_file_write(settings, target, "x")
    target.write_text("x", encoding="utf-8")
    assert cmd_undo(settings, "log") == 0
    assert "d.txt" in capsys.readouterr().out
    assert cmd_undo(settings, "last") == 0
    assert cmd_undo(settings, "last") == 1  # مفيش حاجة تانية


def test_undo_forget_restores_memory_entry(settings):
    from kik.life_memory import LifeMemory

    memory = LifeMemory(settings)
    ok, _message = memory.add("life", "بيحب القهوة السادة")
    assert ok
    entry_id = memory.all()[0].id
    ok, _ = memory.forget(entry_id)
    assert ok
    assert memory.get(entry_id) is None
    ok, message = undo_last(settings)
    assert ok is True
    assert "رجّعت" in message
    restored = memory.all()
    assert any("القهوة" in entry.text for entry in restored)
