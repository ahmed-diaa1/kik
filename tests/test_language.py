"""اختبارات لغة الرد: تتبع رسالة صاحبك، أو تقفلها على لغة."""
from __future__ import annotations

from dataclasses import replace

from kik.language import (
    detect_language,
    language_instructions,
    normalize_reply_language,
    reply_language_label,
    stt_language,
)


def test_detect_language():
    assert detect_language("ازيك يا كيك، عامل ايه؟") == "ar"
    assert detect_language("what's the weather today") == "en"
    assert detect_language("") == "unknown"
    assert detect_language("123 !!!") == "unknown"


def test_detect_mixed():
    assert detect_language("شوف الـ README ده وقولي رأيك") == "mixed"


def test_normalize():
    assert normalize_reply_language(None) == "auto"
    assert normalize_reply_language("AR-EG") == "ar-eg"
    assert normalize_reply_language("مصري") == "ar-eg"
    assert normalize_reply_language("english") == "en"
    assert normalize_reply_language("حاجة غريبة") == "auto"


def test_auto_instructions_keep_dialect(settings):
    text = language_instructions(settings)
    assert "بلغة آخر رسالة" in text
    assert "فصحى" in text


def test_pinned_egyptian(settings):
    active = replace(settings, reply_language="ar-eg")
    text = language_instructions(active)
    assert "بالمصري دايمًا" in text
    assert reply_language_label(active) == "مصري دايمًا"


def test_pinned_english(settings):
    active = replace(settings, reply_language="en")
    assert "Reply in English" in language_instructions(active)


def test_stt_language_defaults_to_arabic(settings):
    assert stt_language(settings) == "ar"
    assert stt_language(replace(settings, stt_language="auto")) == "auto"
