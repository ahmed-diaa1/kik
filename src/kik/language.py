"""لغة الرد: كيك بيرد بلغة صاحبه ولهجته، أو بلغة مقفولة لو صاحبه قفلها.

الإعداد `REPLY_LANGUAGE`:
- `auto` (الافتراضي): يتبع آخر رسالة. عربي → عربي، إنجليزي → إنجليزي،
  ومخلوط → مخلوط. واللهجة زي ما هي، من غير تحويل لفصحى.
- `ar-eg`: مصري دايمًا.
- `ar`: عربي مبسّط دايمًا.
- `en`: إنجليزي دايمًا.
"""
from __future__ import annotations

from .config import Settings

REPLY_LANGUAGES = ("auto", "ar-eg", "ar", "en")

LABELS = {
    "auto": "زي رسالتك (تلقائي)",
    "ar-eg": "مصري دايمًا",
    "ar": "عربي دايمًا",
    "en": "إنجليزي دايمًا",
}


def normalize_reply_language(value: str | None) -> str:
    raw = (value or "").strip().lower().replace("_", "-")
    if raw in {"", "auto", "same", "follow"}:
        return "auto"
    if raw in {"ar-eg", "areg", "egy", "egyptian", "masri", "مصري"}:
        return "ar-eg"
    if raw in {"ar", "arabic", "عربي", "ar-sa", "ar-eg-fusha"}:
        return "ar"
    if raw in {"en", "english", "en-us", "en-gb", "إنجليزي"}:
        return "en"
    return "auto"


def detect_language(text: str) -> str:
    """عربي / إنجليزي / مخلوط / مش معروف — بالحروف بس، من غير أي موديل."""
    body = text or ""
    arabic = sum(1 for char in body if "\u0600" <= char <= "\u06ff")
    latin = sum(1 for char in body if char.isascii() and char.isalpha())
    total = arabic + latin
    if total == 0:
        return "unknown"
    if arabic and latin:
        smaller = min(arabic, latin)
        return "mixed" if smaller / total >= 0.2 else ("ar" if arabic > latin else "en")
    return "ar" if arabic else "en"


def language_instructions(settings: Settings) -> str:
    """السطور اللي بتتحط في البرومبت عن لغة الرد."""
    mode = normalize_reply_language(getattr(settings, "reply_language", "auto"))
    if mode == "en":
        return (
            "## لغة الرد\n"
            "- Reply in English every time, even if the message is in Arabic.\n"
            "- Keep the same warm, short, casual tone; no formal openings."
        )
    if mode == "ar":
        return (
            "## لغة الرد\n"
            "- رد بالعربي دايمًا، حتى لو الرسالة إنجليزي.\n"
            "- عربي مبسّط وقريب من كلام الناس، من غير فصحى ثقيلة."
        )
    if mode == "ar-eg":
        return (
            "## لغة الرد\n"
            "- رد بالمصري دايمًا، حتى لو الرسالة إنجليزي أو فصحى.\n"
            "- استخدم نفس كلمات صاحبك (عوز، كده، بقى، خلاص، تمام) من غير تصحيح."
        )
    return (
        "## لغة الرد\n"
        "- رد بلغة آخر رسالة من صاحبك: عربي → عربي، إنجليزي → إنجليزي، "
        "ولو خلط بينهم رد بنفس الخلط.\n"
        "- لهجته زي ما هي: مصري يبقى مصري. ماتحوّلش كلامه ولا ردك لفصحى، "
        "وماتصحّحش لهجته ولا تترجم كلامه.\n"
        "- لو رسالته كلمة أو رمز مش واضح، رد بنفس اللغة اللي كان بيتكلم بيها قبل كده."
    )


def stt_language(settings: Settings) -> str:
    """لغة التفريغ: عربي افتراضيًا، وبتتحوّل `auto` لو حب يعتمد على الكشف."""
    raw = (getattr(settings, "stt_language", "ar") or "ar").strip().lower()
    return raw or "ar"


def reply_language_label(settings: Settings) -> str:
    return LABELS[normalize_reply_language(getattr(settings, "reply_language", "auto"))]
