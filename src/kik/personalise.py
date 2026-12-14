"""بناء الهوية الشخصية لكل مستخدم على جهازه: صوته ودروسه.

النسخة اللي بتتوزع مافيهاش أي أسلوب حد ولا أي درس من شغل حد. كل مستخدم
بيبني الاتنين من رسايله هو، وبيتخزنوا في `data/personal/` — مش في الكود،
ومش بيتبعتوا في أي نسخة.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable

from .config import Settings

EMPTY_HINT = "(لسه مفيش وصف. بيتكبر من رسايل صاحب الحساب مع الوقت.)"


def personal_dir(settings: Settings) -> Path:
    folder = Path(settings.data_dir) / "personal"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def voice_path(settings: Settings) -> Path:
    return personal_dir(settings) / "owner_voice.md"


def lessons_path(settings: Settings) -> Path:
    return personal_dir(settings) / "lessons.md"


@dataclass
class VoiceStats:
    messages: int
    median_chars: int
    short_ratio: float
    latin_ratio: float
    top_words: list[str]
    emoji: int
    ends_with_dot: float


def analyse(messages: Iterable[str]) -> VoiceStats:
    texts = [text.strip() for text in messages if (text or "").strip()]
    if not texts:
        return VoiceStats(0, 0, 0.0, 0.0, [], 0, 0.0)

    lengths = sorted(len(text) for text in texts)
    median = lengths[len(lengths) // 2]
    short = sum(1 for text in texts if len(text) < 40) / len(texts)
    latin = sum(
        1 for text in texts if sum(ch.isascii() and ch.isalpha() for ch in text) > 0
    ) / len(texts)
    emoji = sum(len(re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", text)) for text in texts)
    dots = sum(1 for text in texts if text.endswith((".", "۔"))) / len(texts)

    counts: dict[str, int] = {}
    for text in texts:
        for word in re.findall(r"[\u0600-\u06ff]{3,}", text):
            counts[word] = counts.get(word, 0) + 1
    top = [word for word, _ in sorted(counts.items(), key=lambda pair: -pair[1])[:8]]

    return VoiceStats(
        messages=len(texts),
        median_chars=median,
        short_ratio=round(short, 2),
        latin_ratio=round(latin, 2),
        top_words=top,
        emoji=emoji,
        ends_with_dot=round(dots, 2),
    )


def render_voice(stats: VoiceStats) -> str:
    if stats.messages == 0:
        return EMPTY_HINT
    return "\n".join(
        [
            "## وصف أسلوب صاحب الحساب (اتبنى من رسايله هو)",
            f"- عدد الرسايل اللي اتحللت: {stats.messages}",
            f"- طول الرسالة المعتاد: {stats.median_chars} حرف",
            f"- نسبة الرسايل القصيرة (أقل من 40 حرف): {int(stats.short_ratio * 100)}%",
            f"- نسبة الرسايل اللي فيها كلمات لاتينية: {int(stats.latin_ratio * 100)}%",
            f"- إيموجي: {stats.emoji}",
            f"- نسبة اللي بينتهي بنقطة: {int(stats.ends_with_dot * 100)}%",
            "- كلمات بتتكرر: " + (", ".join(stats.top_words) if stats.top_words else "مفيش"),
            "",
            "## إزاي أستخدم الوصف ده",
            "- جمل بالطول ده تقريبًا، والقصير أولى.",
            "- المصطلحات اللاتينية بتفضل زي ما هي.",
            "- مفيش مقدمات ولا فزلكة، ولا كلام عن نفسي كمساعد.",
        ]
    )


def build_voice(settings: Settings, messages: Iterable[str]) -> tuple[bool, str]:
    """بيبني وصف الأسلوب من رسايل المستخدم ويكتبه في data/personal."""
    stats = analyse(messages)
    if stats.messages == 0:
        return False, "مفيش رسايل كفاية أبني منها وصف الأسلوب."
    path = voice_path(settings)
    path.write_text(
        f"---\nname: وصف صوت صاحب الحساب\nbuilt: {date.today().isoformat()}\n---\n\n"
        + render_voice(stats),
        encoding="utf-8",
    )
    return True, f"وصف الأسلوب اتبنى من {stats.messages} رسالة واتحفظ في {path.name}."


def load_voice(settings: Settings) -> str:
    """بيرجع الوصف الشخصي لو موجود، وإلا فاضي (مش قالب من حد تاني)."""
    path = voice_path(settings)
    if path.exists():
        text = path.read_text(encoding="utf-8").strip()
        body = text.split("---", 2)[-1].strip() if text.startswith("---") else text
        return "" if body.startswith(EMPTY_HINT) else body
    return ""


def append_lesson(settings: Settings, situation: str, lesson: str, apply_how: str) -> tuple[bool, str]:
    """بيضيف درس لملف المستخدم الشخصي، بنفس الشكل الثابت."""
    path = lessons_path(settings)
    body = path.read_text(encoding="utf-8") if path.exists() else "# دروس من الشغل\n"
    numbers = [int(match) for match in re.findall(r"^## (\d+)\.", body, re.MULTILINE)]
    index = (max(numbers) + 1) if numbers else 1
    title = (lesson or "").strip().splitlines()[0][:60] if (lesson or "").strip() else "درس"
    entry = (
        f"\n## {index}. {title}\n"
        f"**الموقف:** {(situation or '').strip()}\n"
        f"**الدرس:** {(lesson or '').strip()}\n"
        f"**أعمله إزاي:** {(apply_how or '').strip()}\n"
        f"\n> اتضاف في {date.today().isoformat()}\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body.rstrip() + "\n" + entry, encoding="utf-8")
    return True, f"الدرس رقم {index} اتضاف."


def load_lessons(settings: Settings) -> str:
    path = lessons_path(settings)
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()
