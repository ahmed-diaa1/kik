"""الجدول والتذكيرات: قراءة، حفظ، تذكير مرة واحدة، واللي فات."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from kik.timetable import (
    DAYS,
    Timetable,
    catch_up_messages,
    day_index,
    due_reminders,
    missed_classes,
    next_class,
    parse_entries,
    reminder_messages,
    store,
)

LINES = """
السبت 10:00-11:30 شبكات في قاعة 4
السبت 12:00-13:30 قواعد بيانات في قاعة 2
الاثنين 09:00-10:30 رياضة متقطعة
"""


def test_parse_lines():
    entries = parse_entries(LINES)
    assert len(entries) == 3
    first = entries[0]
    assert first.day == 0 and first.start == "10:00" and first.end == "11:30"
    assert "شبكات" in first.course and "قاعة 4" in first.place


def test_parse_json():
    raw = '[{"day": "الأحد", "start": "08:00", "end": "09:30", "course": "فيزياء", "place": "B2"}]'
    entries = parse_entries(raw)
    assert len(entries) == 1
    assert entries[0].day == 1 and entries[0].start == "08:00" and entries[0].place == "B2"


def test_parse_rejects_garbage():
    assert parse_entries("كلام عادي من غير وقت") == []


def test_day_index_aliases():
    assert day_index("السبت") == 0
    assert day_index("saturday") == 0
    assert day_index("الاتنين") == 2
    assert day_index("الجمعة") == 6
    assert day_index("يوم كده") is None


def test_store_replace_and_format(settings):
    table = store(settings)
    assert table.replace(parse_entries(LINES)) == 3
    text = table.format()
    assert "شبكات" in text and "السبت" in text


def test_next_class(settings):
    entries = parse_entries(LINES)
    # يوم سبت الساعة 9 الصبح: أقرب محاضرة 10:00
    saturday = datetime(2026, 12, 12, 9, 0)  # سبت
    assert saturday.strftime("%A").lower() == "saturday"
    found = next_class(entries, saturday)
    assert found is not None
    entry, moment = found
    assert entry.start == "10:00" and moment.hour == 10


def test_due_reminder_window(settings):
    entries = parse_entries(LINES)
    saturday = datetime(2026, 12, 12, 9, 45)  # قبل المحاضرة بربع ساعة
    due = due_reminders(entries, saturday, window_minutes=5)
    assert len(due) == 1 and due[0][0].start == "10:00"


def test_no_reminder_too_early(settings):
    entries = parse_entries(LINES)
    saturday = datetime(2026, 12, 12, 9, 0)
    assert due_reminders(entries, saturday, window_minutes=5) == []


def test_reminder_sent_once(settings):
    store(settings).replace(parse_entries(LINES))
    saturday = datetime(2026, 12, 12, 9, 45)
    first = reminder_messages(settings, saturday, window_minutes=5)
    second = reminder_messages(settings, saturday, window_minutes=5)
    assert len(first) == 1 and "شبكات" in first[0]
    assert second == []  # مفيش تذكير مكرر


def test_missed_while_down(settings):
    store(settings).replace(parse_entries(LINES))
    saturday = datetime(2026, 12, 12, 13, 0)  # بعد المحاضرتين
    messages = catch_up_messages(settings, saturday)
    assert any("فاتك" in message for message in messages)
    assert catch_up_messages(settings, saturday) == []  # مرة واحدة بس


def test_missed_ignores_old(settings):
    store(settings).replace(parse_entries(LINES))
    later = datetime(2026, 12, 14, 23, 0)  # بعد المحاضرة بأكتر من 12 ساعة
    assert missed_classes(parse_entries(LINES), later) == []


def test_empty_timetable(settings):
    assert "مفيش جدول" in store(settings).format()
    assert reminder_messages(settings) == []


def test_tools_roundtrip(settings, call_tool):
    saved = call_tool("save_timetable", schedule=LINES)
    assert "حفظت 3" in saved
    assert "شبكات" in call_tool("my_timetable")
    assert "أقرب محاضرة" in call_tool("next_class_info")


def test_save_timetable_bad_input(settings, call_tool):
    assert "مش قادر أقرا" in call_tool("save_timetable", schedule="كلام من غير وقت")


def test_cli_import(settings, tmp_path, capsys):
    from kik.cli import cmd_timetable

    path = tmp_path / "grid.txt"
    path.write_text(LINES, encoding="utf-8")
    assert cmd_timetable(settings, str(path)) == 0
    out = capsys.readouterr().out
    assert "اتحفظ 3" in out and "شبكات" in out
