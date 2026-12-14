"""فحص الإخراج: هل ده شغل مخصوص للطلب ده، ولا قالب بيتكرر؟

ده مش رأي موديل. دي فحوصات مكتوبة وبتتكرر بنفس النتيجة كل مرة:
- عبارات AI معروفة وممنوعة.
- بدايات قوالب ثابتة ("في هذا المقال"، "من المهم أن نلاحظ").
- كل الجمل بنفس الطول (وده أوضح علامة على القالب).
- رد طويل من غير أي تفصيلة: مفيش رقم، ولا تاريخ، ولا اسم.
- نفس البداية زي رد من الردود الأخيرة.
- إيموجي كتير، أو كلام عن نفسه كـ"مساعد ذكي".
- لينك أو مصدر مفقود لما الكلام فيه معلومة خارجية.

النتيجة قائمة مشاكل بالعربي. القايمة الفاضية = عدّى.
"""
from __future__ import annotations

import json
import re
import statistics
from datetime import datetime
from pathlib import Path

# عبارات ممنوعة: إنجليزي وعربي. مش "أسلوب وحش"، دي علامات نص مولّد.
BANNED_PHRASES = (
    "delve",
    "leverage",
    "seamless",
    "streamline",
    "holistic",
    "robust solution",
    "game-changer",
    "in today's fast-paced",
    "it's important to note",
    "في هذا المقال",
    "في هذا السياق",
    "من المهم أن نلاحظ",
    "من الجدير بالذكر",
    "في عالم اليوم",
    "في الختام",
    "لا شك أن",
    "تجدر الإشارة",
    "أود أن أؤكد",
    "كمساعد ذكي",
    "بصفتي مساعد",
    "نحن نعلم جميعًا",
    "على مر العصور",
    "في ظل التطورات المتسارعة",
)

GENERIC_FILLERS = (
    "متنوع",
    "شامل",
    "عالمي",
    "متكامل",
    "متميز",
    "فريد من نوعه",
    "بشكل كبير",
    "بشكل ملحوظ",
    "various",
    "comprehensive",
    "cutting-edge",
    "state-of-the-art",
)

TEMPLATE_OPENERS = (
    "في هذا",
    "في عالم",
    "من المهم",
    "في الختام",
    "أود أن",
    "دعنا",
    "بالتأكيد",
    "بالطبع",
    "here's",
    "here is a",
    "certainly",
    "absolutely",
)

FIELD_TERMS = (
    "سيبر", "أمن", "شبك", "سيرفر", "سيكيورتي", "security", "network", "soc",
    "بورص", "دواجن", "كتاكيت", "فراخ", "مزرع", "علف",
    "طب", "دوا", "مرض", "قانون", "عقد", "محام", "تشخيص",
    "تصميم", "ui", "ux", "كود", "برمج", "database", "api",
)
DEPTH_MARKERS = (
    "مقابل", "المقايضة", "trade-off", "tradeoff", "عيب", "مشكلة", "بيكسر",
    "حدود", "قيد", "تكلفة", "أداء", "latency", "throughput", "scale",
    "مثال", "زي مثلا", "for example", "e.g.",
)
DEFINITION_ONLY = ("هو عبارة عن", "هي عبارة عن", "is a ", "refers to", "يعني باختصار")

MIN_SPECIFIC_CHARS = 350
UNIFORM_MIN_SENTENCES = 4
UNIFORM_MAX_STDEV = 2.2
MAX_EMOJI = 3
RECENT_OPENINGS = 5


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!؟?])\s+|\n+", text)
    return [part.strip() for part in parts if len(part.strip()) > 3]


def _has_specifics(text: str) -> bool:
    """رقم، أو تاريخ، أو اسم لاتيني، أو رقم هاتف/سعر/إصدار."""
    if re.search(r"\d", text):
        return True
    if re.search(r"[A-Za-z][A-Za-z0-9._-]{2,}", text):
        return True
    if re.search(r"https?://", text):
        return True
    return False


def _is_list(text: str) -> bool:
    """قايمة نقط أو أرقام: طول السطور فيها مش دليل على قالب."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    bullets = [
        line
        for line in lines
        if line.startswith(("-", "*", "•", "–")) or re.match(r"^\d+[.)]", line)
    ]
    return len(bullets) >= 3


def _opening(text: str) -> str:
    body = " ".join((text or "").split())
    return body[:40].lower()


class QualityGuard:
    """بيفحص، وبيعرف يفتكر بدايات الردود الأخيرة عشان يشوف التكرار."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else None

    # ---------- التذكير ----------
    def recent_openings(self, limit: int = RECENT_OPENINGS) -> list[str]:
        if self.path is None or not self.path.exists():
            return []
        openings: list[str] = []
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines()[-40:]:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get("opening"):
                    openings.append(str(row["opening"]))
        except OSError:
            return []
        return openings[-limit:]

    def remember(self, text: str) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(
                        {"ts": datetime.now().isoformat(timespec="seconds"), "opening": _opening(text)},
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        except OSError:
            pass

    # ---------- الفحص ----------
    def check(self, text: str, question: str = "") -> list[str]:
        body = (text or "").strip()
        if not body:
            return []
        lowered = body.lower()
        issues: list[str] = []

        hits = [phrase for phrase in BANNED_PHRASES if phrase.lower() in lowered]
        if hits:
            issues.append("فيه عبارة مستهلكة: " + "، ".join(hits[:3]))

        fillers = [word for word in GENERIC_FILLERS if word.lower() in lowered]
        if len(fillers) >= 3:
            issues.append("كلام عام من غير تفاصيل: " + "، ".join(fillers[:4]))

        first = _opening(body)
        if any(first.startswith(opener) for opener in TEMPLATE_OPENERS):
            issues.append("بدأت بقالب معروف: " + first[:25])

        sentences = _sentences(body)
        if len(sentences) >= UNIFORM_MIN_SENTENCES and not _is_list(body):
            lengths = [len(item) for item in sentences]
            if statistics.pstdev(lengths) < UNIFORM_MAX_STDEV:
                issues.append("كل الجمل بنفس الطول تقريبًا — ده شكل قالب مش كلام")

        if len(body) >= MIN_SPECIFIC_CHARS and not _has_specifics(body):
            issues.append("رد طويل من غير رقم ولا اسم ولا لينك — مفيش تفصيلة تخص الطلب")

        if first in self.recent_openings():
            issues.append("بدأت بنفس بداية رد قريب — غيّر الفتحة")

        emojis = len(re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", body))
        if emojis > MAX_EMOJI:
            issues.append(f"إيموجي كتير ({emojis})")

        if re.search(r"\b(as an ai|as a language model)\b", lowered):
            issues.append("بيتكلم عن نفسه كأنه موديل مش كيك")

        if question and self._generic_field_answer(body, question):
            issues.append(
                "سؤال في مجاله والرد عام: ناقص المصطلح الصح، أو المقايضة، أو مثال ملموس"
            )

        return issues

    @staticmethod
    def _generic_field_answer(answer: str, question: str) -> bool:
        """سؤال في مجاله والرد لسه عام؟"""
        asked = (question or "").lower()
        if not any(term in asked for term in FIELD_TERMS):
            return False
        body = answer.lower()
        if len(answer) < 240:
            return True
        has_depth = any(marker in body for marker in DEPTH_MARKERS)
        has_definition_only = any(marker in body for marker in DEFINITION_ONLY)
        has_specific = bool(re.search(r"\d", answer)) or bool(
            re.search(r"[A-Za-z][A-Za-z0-9._-]{2,}", answer)
        )
        return not has_depth or (has_definition_only and not has_specific)


def rewrite_prompt(text: str, issues: list[str]) -> str:
    """الطلب اللي بيتبعت للموديل عشان يعيد كتابة ردّه."""
    bullets = "\n".join(f"- {issue}" for issue in issues)
    return (
        "الرد اللي كتبته ده فيه مشاكل شكلها قالب مش شغل بني آدم مخصوص للطلب ده:\n"
        f"{bullets}\n\n"
        "أعد كتابة الرد من الأول: نفس المعنى والمعلومات، بس بتفاصيل حقيقية من الطلب "
        "أو من الأدوات اللي استخدمتها، وبشكل مختلف عن أي رد قبله. متزوّدش معلومة "
        "مش متأكد منها. ابعت الرد الجديد بس، من غير أي تعليق عليه.\n\n"
        f"الرد القديم:\n{text}"
    )


def quality_path(settings) -> Path:
    return Path(settings.self_dir) / "outputs.jsonl"
