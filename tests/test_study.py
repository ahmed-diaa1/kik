"""حلقة المذاكرة: SM-2، الكروت المستحقة، وتوليد كروت من مادة حقيقية."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from kik.study import (
    DEFAULT_EASE,
    StudyStore,
    cards_from_text,
    format_due,
    store,
)


@pytest.fixture
def shelf(tmp_path):
    return StudyStore(tmp_path / "study.sqlite")


def test_add_and_get(shelf):
    card_id = shelf.add("شبكات", "يعني إيه IP؟", "عنوان الجهاز على الشبكة")
    card = shelf.get(card_id)
    assert card.front.startswith("يعني إيه") and card.deck == "شبكات"


def test_duplicate_front_not_added_twice(shelf):
    first = shelf.add("شبكات", "سؤال", "إجابة")
    second = shelf.add("شبكات", "سؤال", "إجابة تانية")
    assert first == second
    assert len(shelf.all()) == 1


def test_empty_card_rejected(shelf):
    with pytest.raises(ValueError):
        shelf.add("عام", "  ", "إجابة")


def test_new_card_is_due_immediately(shelf):
    shelf.add("عام", "س", "ج")
    assert len(shelf.due()) == 1


def test_good_grade_pushes_due_date(shelf):
    card_id = shelf.add("عام", "س", "ج")
    now = datetime(2026, 12, 12, 10, 0)
    card, message = shelf.review(card_id, "good", now=now)
    assert card.interval_days >= 2
    assert "هيرجع" in message
    assert shelf.due(now=now + timedelta(hours=1)) == []


def test_again_resets_interval_and_counts_lapse(shelf):
    card_id = shelf.add("عام", "س", "ج")
    now = datetime(2026, 12, 12, 10, 0)
    shelf.review(card_id, "good", now=now)
    card, _ = shelf.review(card_id, "again", now=now)
    assert card.interval_days == 1.0 and card.lapses == 1
    assert card.ease < DEFAULT_EASE


def test_easy_grows_faster_than_hard(shelf):
    easy_id = shelf.add("عام", "أ", "1")
    hard_id = shelf.add("عام", "ب", "2")
    now = datetime(2026, 12, 12, 10, 0)
    for _ in range(3):
        shelf.review(easy_id, "easy", now=now)
        shelf.review(hard_id, "hard", now=now)
    assert shelf.get(easy_id).interval_days > shelf.get(hard_id).interval_days


def test_unknown_grade_and_card(shelf):
    card_id = shelf.add("عام", "س", "ج")
    assert shelf.review(card_id, "ممتاز")[0] is None
    assert shelf.review(999, "good")[0] is None


def test_deck_filter_and_stats(shelf):
    shelf.add("شبكات", "س1", "ج1")
    shelf.add("رياضة", "س2", "ج2")
    assert len(shelf.due(deck="شبكات")) == 1
    stats = shelf.stats()
    assert stats["total"] == 2 and stats["decks"]["شبكات"] == 1


def test_cards_from_text_makes_cloze():
    text = (
        "الشبكة المحلية بتوصل الأجهزة في نفس المكان، والراوتر بيوزع العناوين.\n"
        "بروتوكول TCP بيضمن وصول البيانات بالترتيب الصحيح."
    )
    cards = cards_from_text(text)
    assert cards
    front, back = cards[0]
    assert "____" in front and back and back in text


def test_cards_from_text_skips_short_lines():
    assert cards_from_text("قصير\nبرضه قصير") == []


def test_format_due_lists_cards(shelf):
    shelf.add("عام", "السؤال", "الإجابة")
    text = format_due(shelf.due())
    assert "السؤال" in text and "قيّم" in text


def test_tools_roundtrip(settings, call_tool):
    added = call_tool("study_add_card", front="يعني إيه DNS؟", back="بيحوّل الأسماء لعناوين")
    assert "اتضاف" in added
    due = call_tool("study_due")
    assert "DNS" in due
    graded = call_tool("study_grade", card_id=1, grade="good")
    assert "هيرجع" in graded
    assert "إجمالي" in call_tool("study_stats")


def test_cli_study(settings, capsys):
    from kik.cli import cmd_study

    assert cmd_study(settings, "add", "سؤال | إجابة") == 0
    assert "اتضاف" in capsys.readouterr().out
    assert cmd_study(settings, "due") == 0
    assert "سؤال" in capsys.readouterr().out
    assert cmd_study(settings, "stats") == 0


def test_make_cards_from_indexed_document(settings, tmp_path):
    from kik.doc_index import open_index

    doc = tmp_path / "lecture.txt"
    doc.write_text(
        "# الشبكات\nالشبكة المحلية بتوصل الأجهزة في نفس المكان والراوتر بيوزع العناوين.\n"
        "بروتوكول TCP بيضمن وصول البيانات بالترتيب الصحيح داخل الشبكة.\n",
        encoding="utf-8",
    )
    open_index(settings).add(doc)
    added, message = __import__("kik.study", fromlist=["cards_from_document"]).cards_from_document(
        settings, "lecture.txt"
    )
    assert added >= 1
    assert "كارت" in message
