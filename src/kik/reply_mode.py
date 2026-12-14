"""طريقة الرد: نص، صوت، ولا تلقائي حسب الرسالة.

الإعداد `REPLY_MODE`:
- `auto` (الافتراضي): سؤال قصير → رد نصي قصير. كلام طويل أو رد طويل →
  فويس نوت كمان، بس لو الصوت مفتوح أصلًا (`VOICE_REPLIES=true`).
- `text`: نص بس، مهما كان.
- `voice`: فويس نوت مع كل رد.

النص بيتبعت دايمًا؛ الصوت زيادة عليه، عشان لو الصوت مشتغلش يبقى الرد وصل.
"""
from __future__ import annotations

from .config import Settings

REPLY_MODES = ("auto", "text", "voice")

LABELS = {"auto": "تلقائي حسب الرسالة", "text": "نص بس", "voice": "صوت دايمًا"}

# حدود بسيطة ومكتوبة: أقصر من كده يعتبر سؤال سريع
SHORT_MESSAGE_CHARS = 120
SHORT_REPLY_CHARS = 220
MIN_VOICE_CHARS = 40


def normalize_reply_mode(value: str | None) -> str:
    raw = (value or "").strip().lower()
    if raw in {"voice", "audio", "صوت"}:
        return "voice"
    if raw in {"text", "نص"}:
        return "text"
    return "auto"


def wants_voice(
    settings: Settings, user_text: str = "", reply_text: str = ""
) -> tuple[bool, str]:
    """هل نبعت فويس نوت مع الرد؟ بيرجع (أيوه/لأ، السبب)."""
    mode = normalize_reply_mode(getattr(settings, "reply_mode", "auto"))
    reply = (reply_text or "").strip()
    if not reply:
        return False, "مفيش رد"
    if mode == "text":
        return False, "الوضع نص بس"

    if mode == "voice":
        return True, "الوضع صوت دايمًا"

    # auto
    if not getattr(settings, "voice_replies", False):
        return False, "الصوت مقفول (VOICE_REPLIES=false)"
    if len(reply) < MIN_VOICE_CHARS:
        return False, "الرد قصير، مفيش داعي لصوت"
    if len((user_text or "").strip()) <= SHORT_MESSAGE_CHARS and len(reply) <= SHORT_REPLY_CHARS:
        return False, "سؤال قصير → رد نصي قصير"
    return True, "كلام طويل والصوت مفتوح"


def reply_mode_label(settings: Settings) -> str:
    return LABELS[normalize_reply_mode(getattr(settings, "reply_mode", "auto"))]
