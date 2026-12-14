"""طبقة تحقق بتمشي على كل رد، مش فحص في الآخر.

القواعد اللي بتتفحص فعليًا (كود، مش سطور في البرومبت):
1. اللغة: لو صاحبه بيحب المصري، الرد مش يطلع إنجليزي من غير سبب.
2. ادعاء الشغل: كلمة زي "تم" أو "عملت" من غير أي أداة اتنفذت في الدور ده.
3. الفاضي: رد فاضي أو مسافات بس.
4. الشراء: أي كلام عن دفع أو شراء من غير موافقة صريحة.
5. معايير الإنجاز: مهارة اتحملت في الدور ده وما اتحققتش معاييرها، أو معيار
   مش متحقق والتقرير عدّاه بصمت (التفاصيل في `completion.py`).

النتيجة: قائمة مخالفات، و`finish_answer` بيلزق سطر واحد صريح في آخر الرد
بدل ما يخبي المشكلة.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

ARABIC = re.compile(r"[\u0600-\u06FF]")
LATIN = re.compile(r"[A-Za-z]")
CODE_OR_URL = re.compile(r"```.*?```|`[^`]+`|https?://\S+", re.DOTALL)
CLAIM = re.compile(r"(^|\s)(تم|خلصت|عملت|نفذت|بعتت|حجزت|سجلت)(?=[\s.،,:!؟]|$)")
MONEY = re.compile(r"(اشتري|اشترى|ادفع|دفعت|حجزت تذكرة|payment|purchase)", re.IGNORECASE)


@dataclass
class Violation:
    code: str
    message: str


def _strip_noise(text: str) -> str:
    return CODE_OR_URL.sub(" ", text or "")


def arabic_ratio(text: str) -> float:
    clean = _strip_noise(text)
    arabic = len(ARABIC.findall(clean))
    latin = len(LATIN.findall(clean))
    total = arabic + latin
    if total == 0:
        return 0.0
    return arabic / total


def tool_calls_in(turn) -> int:
    """عدد نداءات الأدوات في الدور ده (لو معروف)."""
    if turn is None:
        return 0
    for attribute in ("tool_calls", "tool_call_count", "tool_names"):
        value = getattr(turn, attribute, None)
        if value is None:
            continue
        try:
            return len(value)
        except TypeError:
            return int(value)
    return 0


def validate_output(
    text: str,
    settings=None,
    turn=None,
    user_text: str = "",
    trace=None,
) -> list[Violation]:
    """بيرجع المخالفات. قائمة فاضية = الرد نضيف."""
    body = (text or "").strip()
    problems: list[Violation] = []
    if not body:
        return [Violation("empty", "الرد فاضي.")]

    language = getattr(settings, "reply_language", "auto") or "auto"
    wants_arabic = language.startswith("ar") or (language == "auto" and bool(ARABIC.search(user_text or "")))
    if wants_arabic and arabic_ratio(body) < 0.2:
        problems.append(Violation("language", "الرد طلع مش بالمصري."))

    if CLAIM.search(body) and tool_calls_in(turn) == 0:
        problems.append(Violation("claim_without_action", "فيه كلام إن حاجة اتعملت من غير أداة اتنفذت."))

    if MONEY.search(body) and "موافق" not in body and "موافقة" not in body:
        problems.append(Violation("money", "فيه كلام عن دفع من غير ما يتأكد إن صاحبه وافق."))

    problems.extend(completion_problems(body, trace))
    return problems


def _mentions(text: str, criterion: str) -> bool:
    """هل الرد ذكر المعيار بكلامه؟ نص كلمات المعيار كفاية."""
    words = [word for word in re.split(r"[\s،,.()«»:!؟\-]+", criterion) if len(word) >= 3]
    if not words:
        return False
    hits = sum(1 for word in words if word in text)
    return hits >= max(2, len(words) // 2)


def completion_problems(text: str, trace) -> list[Violation]:
    """معايير الإنجاز: مهارة اتحملت وما اتحققتش، أو معيار مش متحقق واتعدى بصمت.

    القاعدة: المهارة اللي اتحملت لازم يكون لها فحص، والفحص اللي فيه معيار
    مش متحقق لازم يبان في التقرير. لو ما بانش، الطبقة دي بتضيف سطر باسمه.
    """
    if trace is None:
        return []
    loaded = list(getattr(trace, "skills_loaded", []) or [])
    completions = getattr(trace, "completions", {}) or {}
    problems: list[Violation] = []
    for name in loaded:
        check = completions.get(name)
        if check is None:
            problems.append(
                Violation(
                    "completion_missing",
                    f"حمّلت مهارة {name} وما اتحققتش من معايير إنجازها قبل التسليم.",
                )
            )
            continue
        failed = list(getattr(check, "failed", []) or [])
        if not failed:
            continue
        first = failed[0]
        if _mentions(text or "", first.criterion):
            continue
        problems.append(
            Violation(
                "completion_failed",
                f"معيار مش متحقق في {name}: {first.criterion} — {first.evidence}",
            )
        )
    return problems


def format_notes(problems: list[Violation]) -> str:
    """سطر واحد صريح يتلزق في آخر الرد."""
    if not problems:
        return ""
    shown = problems[:2]
    lines = "\n".join(f"- {problem.message}" for problem in shown)
    return f"\n\n⚠️ تحقق آلي: {lines}"
