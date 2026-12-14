"""القراءة الراجعة: يقول فهم إيه، ويستنى أيوه قبل التنفيذ."""
from __future__ import annotations

from dataclasses import replace

import pytest

from kik.readback import (
    ReadbackStore,
    format_readback,
    low_confidence,
    needs_readback,
    parse_reply,
    store,
)


def test_consequential_request_needs_readback():
    assert needs_readback("ابعت رسالة لسامي") is True
    assert needs_readback("امسح الملف ده") is True
    assert needs_readback("احجز لي تذكرة") is True


def test_plain_question_does_not_need_readback():
    assert needs_readback("الجو عامل ايه النهارده") is False


def test_low_confidence_always_needs_readback():
    assert needs_readback("تمام", low_confidence=True) is True


@pytest.mark.parametrize("reply", ["أيوه", "ايوه", "ماشي", "تمام", "صح", "yes", "OK"])
def test_yes_words(reply):
    assert parse_reply(reply) == "yes"


@pytest.mark.parametrize("reply", ["لأ", "لا", "غلط", "مش كده", "بلاش", "no"])
def test_no_words(reply):
    assert parse_reply(reply) == "no"


def test_unclear_reply():
    assert parse_reply("هو انت فاهم") == "unclear"
    assert parse_reply("") == "unclear"


def test_store_save_and_resolve_yes(settings):
    queue = store(settings)
    queue.save("42", "ابعت الرسالة")
    verdict, pending = queue.resolve("42", "أيوه")
    assert verdict == "yes" and pending.text == "ابعت الرسالة"
    assert queue.latest("42") is None


def test_store_resolve_no_clears(settings):
    queue = store(settings)
    queue.save("42", "امسح الملف")
    verdict, _ = queue.resolve("42", "لأ")
    assert verdict == "no" and queue.latest("42") is None


def test_store_resolve_nothing_pending(settings):
    assert store(settings).resolve("99", "أيوه") == ("none", None)


def test_store_stale_request_expires(settings):
    queue = store(settings)
    queue.save("42", "ابعت")
    queue._connect  # موجود
    pending = queue.latest("42")
    assert pending is not None
    import time

    pending.created_at = time.time() - 3600
    queue.clear("42")
    queue.save("42", "ابعت")
    with queue._connect() as conn:
        conn.execute("UPDATE pending_readback SET created_at = ? WHERE chat_id = '42'", (time.time() - 3600,))
        conn.commit()
    verdict, _ = queue.resolve("42", "أيوه")
    assert verdict == "stale"


def test_new_request_replaces_old(settings):
    queue = store(settings)
    queue.save("42", "الطلب الأول")
    queue.save("42", "الطلب التاني")
    assert queue.latest("42").text == "الطلب التاني"


def test_format_readback_shows_text_and_asks(settings):
    text = format_readback("ابعت رسالة", "محتاج أتأكد")
    assert "ابعت رسالة" in text and "أيوه" in text and "محتاج أتأكد" in text


def test_low_confidence_thresholds():
    assert low_confidence(-1.2) is True
    assert low_confidence(-0.2) is False
    assert low_confidence(None, 0.9) is True


def test_dialect_model_overrides_default(settings):
    from kik.stt_local import model_name

    dialect = replace(settings, whisper_dialect_model="moeshawky/faster-whisper-small-egyptian-arabic")
    assert model_name(dialect) == "moeshawky/faster-whisper-small-egyptian-arabic"
    assert model_name(settings) == settings.whisper_model


def test_readback_mode_off(settings):
    quiet = replace(settings, readback_mode="off")
    assert quiet.readback_mode == "off"
