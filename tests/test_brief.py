"""موجز الصبح: من بيانات حقيقية بس، ومرة واحدة في اليوم."""
from __future__ import annotations

from datetime import date, datetime

from kik.brief import build_brief, catch_up_brief, mark_sent, was_sent
from kik.timetable import parse_entries, store


def test_brief_has_arabic_date(settings):
    text = build_brief(settings, date(2026, 12, 12))
    assert "السبت" in text and "12 ديسمبر 2026" in text


def test_empty_day_is_said_plainly(settings):
    text = build_brief(settings, date(2026, 12, 12))
    assert "مفيش محاضرات" in text


def test_brief_lists_today_classes_only(settings):
    store(settings).replace(parse_entries("السبت 10:00-11:30 شبكات في قاعة 4\nالاثنين 09:00 رياضة"))
    saturday = build_brief(settings, date(2026, 12, 12))
    monday = build_brief(settings, date(2026, 12, 14))
    assert "شبكات" in saturday and "رياضة" not in saturday
    assert "رياضة" in monday and "شبكات" not in monday


def test_brief_mentions_offline_queue(settings):
    from kik.offline import defer

    defer(settings, "scout", {}, "كشّاف")
    text = build_brief(settings, date(2026, 12, 12))
    assert "مستنية لما النت يرجع" in text


def test_brief_marks_late(settings):
    text = build_brief(settings, date(2026, 12, 12), late=True)
    assert "متأخر" in text


def test_brief_sent_once_per_day(settings):
    today = date(2026, 12, 12)
    key = f"brief:{today.isoformat()}"
    assert was_sent(settings, key) is False
    mark_sent(settings, key)
    assert was_sent(settings, key) is True


def test_catch_up_returns_once(settings):
    moment = datetime(2026, 12, 12, 11, 0)
    first = catch_up_brief(settings, moment)
    second = catch_up_brief(settings, moment)
    assert "متأخر" in first
    assert second == ""


def test_cli_brief(settings, capsys):
    from kik.cli import cmd_brief

    assert cmd_brief(settings) == 0
    assert "صباح الخير" in capsys.readouterr().out


def test_late_brief_not_before_its_hour(settings):
    from kik.brief import brief_hour

    assert brief_hour(settings) == 8
    early = datetime(2026, 12, 12, 6, 30)
    assert catch_up_brief(settings, early) == ""


def test_brief_hour_from_cron(settings):
    from dataclasses import replace

    from kik.brief import brief_hour

    custom = replace(settings, brief_cron="30 6 * * *")
    assert brief_hour(custom) == 6
    broken = replace(settings, brief_cron="")
    assert brief_hour(broken) == 8
