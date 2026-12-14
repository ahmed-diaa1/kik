"""السرعة: سؤال بسيط ياخد طريق قصير.

ثلاث حاجات بتتقرر من نص الرسالة:
1. موديل صغير لو السؤال بسيط (لو `FAST_MODEL` متظبط).
2. أدوات أقل لو مش محتاج أدوات (مفيش ملفات ولا جدول ولا صور).
3. الرد بيتبعت أول ما يبدأ يتكتب (streaming) في الشات المحلي.

كل ده مقفول بأمان: لو مش متأكد، بيرجع للطريق الكامل.
"""
from __future__ import annotations

import re

from .config import Settings

TOOL_WORDS = re.compile(
    r"(ملف|فايل|مجلد|ابحث|بحث|ويب|لينك|رابط|ابعت|بعت|رسالة|تليجرام|"
    r"جيميل|ايميل|إيميل|كالندر|درايف|جدول|محاضرة|ميعاد|تنبيه|فكرني|"
    r"احجز|حجز|اشتري|دفع|سعر|صورة|صور|كاميرا|فيديو|صوت|سجل|سجّل|"
    r"اكتب|اعمل|نفّذ|نفذ|شغّل|شغل|احسب|حول|لخص|ترجم|pdf|word|excel|docx)",
    re.IGNORECASE,
)
SIMPLE_MAX_CHARS = 160


def is_simple(text: str) -> bool:
    """سؤال قصير من غير أي إشارة لأداة = بسيط."""
    body = (text or "").strip()
    if not body or len(body) > SIMPLE_MAX_CHARS:
        return False
    if "```" in body:
        return False
    return TOOL_WORDS.search(body) is None


def fast_model(settings: Settings) -> str:
    return (getattr(settings, "fast_model", "") or "").strip()


def pick_model(settings: Settings, text: str) -> str | None:
    """None = سيب الموديل الافتراضي. غير كده = الموديل اللي يشتغل على السؤال ده."""
    if getattr(settings, "router_enabled", False):
        return None
    fast = fast_model(settings)
    if fast and is_simple(text):
        return fast
    return None


def tool_profile(text: str) -> str:
    """"chat" = أدوات قليلة، "full" = كل حاجة."""
    return "chat" if is_simple(text) else "full"
