"""اختبارات بناء الهوية الشخصية لكل مستخدم: من رسايله هو."""
from __future__ import annotations

from kik.personalise import (
    analyse,
    append_lesson,
    build_voice,
    lessons_path,
    load_lessons,
    load_voice,
    render_voice,
    voice_path,
)


def test_analyse_empty():
    stats = analyse([])
    assert stats.messages == 0
    assert render_voice(stats).startswith("(لسه مفيش وصف")


def test_analyse_counts():
    stats = analyse(["عايز الفيديو", "تمام", "لا مش كده، بص تاني", "cloud و SOC"])
    assert stats.messages == 4
    assert stats.latin_ratio > 0
    assert stats.short_ratio > 0


def test_build_and_load_voice(settings):
    assert load_voice(settings) == ""
    ok, message = build_voice(settings, ["عايز حاجة", "تمام", "بص هنا"])
    assert ok, message
    assert voice_path(settings).exists()
    assert "اتبنى من رسايله" in load_voice(settings)


def test_build_voice_needs_messages(settings):
    ok, message = build_voice(settings, [])
    assert not ok and "رسايل" in message


def test_lessons_append_and_load(settings):
    assert load_lessons(settings) == ""
    ok, message = append_lesson(settings, "الموقف", "الدرس", "الخطوة")
    assert ok, message
    body = lessons_path(settings).read_text(encoding="utf-8")
    assert "**الموقف:**" in body and "**أعمله إزاي:**" in body
    assert "الدرس" in load_lessons(settings)
