"""سؤال وجواب على ترانسكريبتات الاجتماعات، بالمعنى مش بالكلمة الحرفية.

إزاي "معنى" من غير موديل embeddings؟ قاموس مرادفات مكتوب بالإيد (عربي/مصري +
إنجليزي) بيوسّع السؤال لكلمات تانية بتقول نفس الحاجة: "ميزانية" → مصروفات،
مبلغ، تكلفة، فلوس، budget. وبعد كده ترتيب BM25 مبسّط على المقاطع.

الحدود بصراحة: ده مش embeddings. لو الكلام اتقال بكلمة ملهاش مرادف في القاموس،
مش هيتلاقى. القاموس في `SYNONYMS` وبيتوسّع بإيد، ومكتوب في README.

كل إجابة بترجع الاجتماع + الوقت، ولو مفيش حاجة بتقول "مفيش ذكر" بدل التخمين.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Settings

SYNONYMS: dict[str, tuple[str, ...]] = {
    "ميزانية": ("مصروفات", "مبلغ", "تكلفة", "فلوس", "مصاريف", "budget", "cost", "money"),
    "مصروفات": ("ميزانية", "مصاريف", "تكلفة", "spending", "expenses"),
    "موعد": ("ميعاد", "وقت", "deadline", "schedule", "تاريخ"),
    "تسليم": ("موعد", "deadline", "submit", "submission", "تسليم الواجب"),
    "واجب": ("assignment", "homework", "تكليف", "مشروع"),
    "امتحان": ("اختبار", "exam", "quiz", "final"),
    "قرار": ("اتفقنا", "اتفقوا", "قررنا", "قرروا", "decision", "agreed", "خلاصة"),
    "مشكلة": ("عطل", "مشاكل", "problem", "issue", "bug", "خطأ"),
    "حل": ("solution", "fix", "حلينا", "اصلاح", "إصلاح"),
    "شغل": ("work", "job", "task", "مهمة", "project"),
    "فريق": ("team", "المجموعة", "group", "زمايلي"),
    "سيرفر": ("server", "خادم", "سيرفرات", "hosting"),
    "شبكة": ("network", "networking", "اتصال", "connection"),
    "امن": ("أمن", "security", "حماية", "اختراق", "vulnerability"),
    "دراسة": ("study", "مذاكرة", "محاضرة", "lecture", "كورس"),
    "مشروع": ("project", "assignment", "شغل", "capstone"),
}

STOPWORDS = {
    "ايه", "إيه", "قالوا", "قال", "قيل", "عن", "في", "ال", "على", "مين", "هل",
    "كان", "كانوا", "what", "did", "they", "say", "about", "the", "was", "were",
    "و", "أو", "or", "and", "من", "عشان", "يعني",
}

MAX_HITS = 6
MIN_SCORE = 0.35


@dataclass
class Hit:
    meeting_id: str
    meeting_label: str
    when: str
    stamp: str
    speaker: str
    text: str
    score: float

    def cite(self) -> str:
        return (
            f"[{self.stamp}] {self.meeting_label} ({self.meeting_id}) — "
            f"{self.speaker}: {self.text}"
        )


DIACRITICS = "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0670"


def _norm(word: str) -> str:
    """تطبيع عربي بسيط: شيل التشكيل، وحّد الألف والياء والتاء المربوطة، وشيل ال. """
    body = (word or "").lower().translate({ord(char): None for char in DIACRITICS})
    for source, target in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه"), ("ؤ", "و"), ("ئ", "ي")):
        body = body.replace(source, target)
    if body.startswith("ال") and len(body) > 3:
        body = body[2:]
    return body


def _tokens(text: str) -> list[str]:
    raw = re.findall(r"[\w\u0600-\u06ff]+", (text or "").lower())
    words = [_norm(word) for word in raw]
    stops = {_norm(word) for word in STOPWORDS}
    return [word for word in words if word and word not in stops and len(word) > 1]


SYNONYMS_NORM: dict[str, tuple[str, ...]] = {
    _norm(key): tuple(_norm(value) for value in values)
    for key, values in SYNONYMS.items()
}


def expand(question: str) -> set[str]:
    """كلمات السؤال + مرادفاتها من القاموس (بعد التطبيع)."""
    words = set(_tokens(question))
    for word in list(words):
        for key, values in SYNONYMS_NORM.items():
            if word == key or word in values:
                words.add(key)
                words.update(values)
    return words


def parse_transcript(path: Path) -> list[dict[str, Any]]:
    """بيقرا ترانسكريبت الاجتماع: سطور على شكل [mm:ss] متكلم N: النص."""
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    pattern = re.compile(r"^\[(?P<stamp>\d{1,2}:\d{2}(?::\d{2})?)\]\s*(?P<rest>.*)$")
    for line in path.read_text(encoding="utf-8").splitlines():
        match = pattern.match(line.strip())
        if not match:
            continue
        rest = match.group("rest")
        speaker, _, text = rest.partition(":")
        rows.append(
            {
                "stamp": match.group("stamp"),
                "speaker": (speaker or "؟").strip(),
                "text": (text or rest).strip(),
            }
        )
    return rows


def score_row(row: dict[str, Any], words: set[str], corpus: list[dict[str, Any]]) -> float:
    """BM25 مبسّط على كلمات السؤال الموسّعة."""
    text_tokens = _tokens(row.get("text", ""))
    if not text_tokens or not words:
        return 0.0
    total = len(corpus) or 1
    avg_len = sum(len(_tokens(item.get("text", ""))) for item in corpus) / total or 1
    score = 0.0
    for word in words:
        if word not in text_tokens:
            continue
        frequency = text_tokens.count(word)
        docs_with = sum(1 for item in corpus if word in _tokens(item.get("text", ""))) or 1
        idf = math.log(1 + (total - docs_with + 0.5) / (docs_with + 0.5))
        score += idf * (frequency * 2.2) / (frequency + 1.2 * (0.25 + 0.75 * len(text_tokens) / avg_len))
    return round(score, 3)


class MeetingQA:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.folder = Path(settings.data_dir) / "meetings"

    def _meetings(self) -> list[tuple[str, str, Path]]:
        from .meetings import MeetingStore

        store = MeetingStore(self.folder)
        rows = []
        for record in store.list(limit=50):
            if record.transcript_path and Path(record.transcript_path).exists():
                rows.append((record.id, record.label, Path(record.transcript_path)))
        return rows

    def ask(self, question: str, meeting_id: str = "", limit: int = MAX_HITS) -> tuple[bool, str]:
        clean = (question or "").strip()
        if not clean:
            return False, "اكتب سؤالك."

        meetings = self._meetings()
        if meeting_id:
            meetings = [row for row in meetings if row[0] == meeting_id]
        if not meetings:
            return False, "مفيش ترانسكريبتات محفوظة أسأل عليها."

        words = expand(clean)
        hits: list[Hit] = []
        for mid, label, path in meetings:
            rows = parse_transcript(path)
            for row in rows:
                score = score_row(row, words, rows)
                if score >= MIN_SCORE:
                    hits.append(
                        Hit(mid, label, "", row["stamp"], row["speaker"], row["text"], score)
                    )
        hits.sort(key=lambda hit: hit.score, reverse=True)
        top = hits[:limit]
        if not top:
            return True, (
                f"مفيش ذكر لـ \"{clean}\" في الترانسكريبتات اللي عندي. "
                "مش هخمّن — لو عايز، هات الاجتماع اللي فيه الكلام ده وأنا أفرّغه."
            )

        lines = [f"اللي لقته في الكلام عن \"{clean}\":"]
        for hit in top:
            lines.append(f"- {hit.cite()}")
        lines.append("")
        lines.append("كل سطر مكتوب معاه الاجتماع والوقت. لو مفيش سطر بيجاوب بالظبط، قول كده.")
        return True, "\n".join(lines)

    def day_summary(self, meeting_id: str = "") -> str:
        """ملخص سريع: كام اجتماع وكام مقطع وامتى."""
        meetings = self._meetings()
        if not meetings:
            return "مفيش اجتماعات متفرغة."
        rows = []
        for mid, label, path in meetings[:5]:
            count = len(parse_transcript(path))
            rows.append(f"- {label} ({mid}): {count} مقطع")
        return "\n".join(rows)
