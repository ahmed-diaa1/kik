from __future__ import annotations

from pathlib import Path

import pytest

from kik.self_model import SECTIONS, SelfModel


@pytest.fixture
def model(tmp_path):
    store = SelfModel(tmp_path / "self", git_enabled=False)
    store.init()
    return store


def test_init_creates_file_with_sections(model):
    text = model.read()
    assert "# ملف كيك عن نفسه" in text
    for heading in SECTIONS.values():
        assert heading in text


def test_append_to_section(model):
    model.append("lessons", "اتعلمت إن الاختبار قبل الشغل بيوفر وقت")
    text = model.read()
    lessons = text.split(SECTIONS["lessons"], 1)[1].split("##", 1)[0]
    assert "اتعلمت إن الاختبار" in lessons


def test_append_keeps_sections_separate(model):
    model.append("strengths", "سريع في قراءة الملفات")
    model.append("failures", "نسيت أراجع وعد")
    text = model.read()
    assert "سريع في قراءة الملفات" in text.split(SECTIONS["failures"])[0]
    assert "نسيت أراجع وعد" in text.split(SECTIONS["failures"])[1]


def test_append_unknown_section(model):
    with pytest.raises(ValueError) as caught:
        model.append("mood", "حاجة")
    assert "قسم مش معروف" in str(caught.value)


def test_append_empty_text(model):
    with pytest.raises(ValueError):
        model.append("lessons", "   ")


def test_for_prompt_truncates(model):
    model.append("lessons", "ا" * 5000)
    assert len(model.for_prompt(limit=300)) == 300


def test_for_prompt_on_fresh_model(tmp_path):
    """حتى الملف الفاضي بيرجع القالب، عشان كيك يعرف الأقسام من أول جلسة."""
    store = SelfModel(tmp_path / "self2", git_enabled=False)
    assert "ملف كيك عن نفسه" in store.for_prompt()


def test_week_id_format(model):
    import datetime

    week = model.week_id(datetime.datetime(2026, 12, 13))
    assert week.startswith("2026-W") and len(week.split("-W")[1]) == 2


def test_save_review_writes_file_and_decision(model):
    path = model.save_review(
        what_worked="الاختبارات",
        what_didnt="التوثيق",
        one_change="أكتب توثيق لكل أداة",
        stats="- ردود: 3",
        week="2026-W50",
    )
    assert path.exists()
    body = path.read_text(encoding="utf-8")
    assert "اللي اشتغل" in body and "الاختبارات" in body
    assert "تغيير واحد" in body and "أكتب توثيق" in body
    assert "أرقام الأسبوع" in body

    text = model.read()
    decisions = text.split(SECTIONS["decisions"], 1)[1]
    assert "مراجعة 2026-W50" in decisions


def test_reviews_listing(model):
    model.save_review("a", "b", "c", week="2026-W49")
    model.save_review("a", "b", "d", week="2026-W50")
    files = model.reviews()
    assert len(files) == 2
    assert files[0].stem == "2026-W50"


def test_latest_review(model):
    assert "مفيش" in model.latest_review()
    model.save_review("اشتغل", "ماشتغلش", "تغيير", week="2026-W50")
    assert "اشتغل" in model.latest_review()


def test_stats(model):
    model.append("lessons", "درس")
    model.save_review("a", "b", "c", week="2026-W50")
    stats = model.stats()
    assert stats["entries"] >= 2
    assert stats["reviews"] == 1


def test_git_commit_when_enabled(tmp_path):
    store = SelfModel(tmp_path / "self3")
    store.init()
    if not store._ensure_git():
        pytest.skip("git مش متاح")
    store.append("lessons", "درس بيتكتب في git")
    assert "self:" in store.history()
