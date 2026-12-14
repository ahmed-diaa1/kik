"""اختبارات وضع الترجمة: كشف لكل جملة، وحماية المصطلحات، والترانسكريبت."""
from __future__ import annotations

from kik.interpreter import (
    Interpreter,
    add_term,
    chunk,
    detect_utterance,
    load_terms,
    target_for,
)


def fake_translator(text, target):
    """مترجم وهمي: بيعلّم اللغة الهدف وبيسيب الرموز المحمية زي ما هي."""
    return True, f"<{target}> {text}"


def test_detect_per_utterance():
    assert detect_utterance("ازيك يا صاحب الحساب، عامل ايه") == "ar"
    assert detect_utterance("the server is down") == "en"
    assert detect_utterance("c'est déjà fait, les gars") == "fr"
    assert detect_utterance("") == "unknown"


def test_targets_by_speaker():
    assert target_for("owner") == "en"
    assert target_for("other") == "ar"


def test_terms_are_pinned(settings):
    ok, _ = add_term(settings, "بورصة")
    assert ok
    ok, _ = add_term(settings, "بورصة")
    assert ok
    assert load_terms(settings) == ["بورصة"]


def test_latin_terms_survive_translation(settings):
    interpreter = Interpreter(settings, translator=fake_translator)
    entry = interpreter.handle("الـ DNS واقع والـ TCP/IP مش شغال", speaker="owner")
    assert entry.ok
    assert "DNS" in entry.translated
    assert "TCP/IP" in entry.translated
    assert entry.detected == "ar"
    assert entry.target == "en"


def test_pinned_arabic_term_survives(settings):
    add_term(settings, "بورصة")
    interpreter = Interpreter(settings, translator=fake_translator)
    entry = interpreter.handle("الكلام عن البورصة النهارده", speaker="owner")
    assert "بورصة" in entry.translated


def test_same_language_skips_translation(settings):
    calls = []
    interpreter = Interpreter(settings, translator=lambda text, target: calls.append(1) or (True, "x"))
    entry = interpreter.handle("good morning everyone", speaker="owner", at="10:00:00")
    assert entry.translated == "good morning everyone"
    assert calls == []


def test_other_speaker_gets_arabic(settings):
    interpreter = Interpreter(settings, translator=fake_translator)
    entry = interpreter.handle("the budget is approved", speaker="other")
    assert entry.target == "ar"
    assert entry.translated.startswith("<ar>")


def test_failed_translation_is_reported(settings):
    interpreter = Interpreter(settings, translator=lambda text, target: (False, "الموديل وقع"))
    entry = interpreter.handle("ازيك", speaker="owner")
    assert not entry.ok
    assert "وقع" in entry.note


def test_chunking():
    text = " ".join(["كلمة"] * 100)
    pieces = chunk(text, size=40)
    assert len(pieces) > 1
    assert all(len(piece) <= 45 for piece in pieces)


def test_transcript_and_save(settings, tmp_path):
    interpreter = Interpreter(settings, translator=fake_translator)
    interpreter.handle("ازيك", speaker="owner", at="09:00:00")
    interpreter.handle("hello", speaker="other", at="09:00:05")
    text = interpreter.transcript()
    assert "owner" in text and "other" in text
    assert "09:00:00" in text
    path = interpreter.save(tmp_path)
    assert path.exists() and path.suffix == ".json"
