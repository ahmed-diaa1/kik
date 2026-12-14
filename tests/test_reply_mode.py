"""اختبارات طريقة الرد: نص / صوت / تلقائي."""
from __future__ import annotations

from dataclasses import replace

from kik.reply_mode import normalize_reply_mode, reply_mode_label, wants_voice

LONG = "ده رد طويل شوية. " * 30


def test_modes(settings):
    assert normalize_reply_mode("صوت") == "voice"
    assert normalize_reply_mode("TEXT") == "text"
    assert normalize_reply_mode("") == "auto"
    assert reply_mode_label(replace(settings, reply_mode="voice")) == "صوت دايمًا"


def test_text_mode_never_sends_voice(settings):
    active = replace(settings, reply_mode="text", voice_replies=True)
    ok, why = wants_voice(active, "سؤال طويل " * 20, LONG)
    assert not ok and "نص" in why


def test_voice_mode_always(settings):
    active = replace(settings, reply_mode="voice", voice_replies=False)
    ok, why = wants_voice(active, "ازيك", "أهلاً يا صاحب الحساب.")
    assert ok and "صوت" in why


def test_auto_short_question_stays_text(settings):
    active = replace(settings, reply_mode="auto", voice_replies=True)
    ok, why = wants_voice(active, "الساعة كام؟", "الساعة 3 ونص.")
    assert not ok and "قصير" in why


def test_auto_long_with_voice_on(settings):
    active = replace(settings, reply_mode="auto", voice_replies=True)
    ok, why = wants_voice(active, "احكيلي بالتفصيل " * 10, LONG)
    assert ok


def test_auto_long_but_voice_off(settings):
    active = replace(settings, reply_mode="auto", voice_replies=False)
    ok, why = wants_voice(active, "احكيلي بالتفصيل " * 10, LONG)
    assert not ok and "VOICE_REPLIES" in why


def test_empty_reply(settings):
    ok, _ = wants_voice(replace(settings, reply_mode="voice"), "ازيك", "   ")
    assert not ok
