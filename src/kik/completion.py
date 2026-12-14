"""معايير الإنجاز: كل مهارة بتقول إزاي تعرف إن شغلها خلص صح.

الفكرة جاية من تجربة صاحب كيك: المهارة بتنتهي بقسم "Completion criteria"
فيه شروط مكتوبة (اتحقق/ما اتحققش)، وكيك مش بيسلّم تقرير قبل ما يعدي على
كل شرط ويقول نتيجته. الشرط اللي ما اتحققش بيتقال بالاسم في التقرير،
مش بيتعدى بصمت.

ده **مش** بديل الفحص العام في `validate.py` (اللغة، الادعاءات، الفلوس).
ده فحص تاني: خاص بكل مهمة، وبشروط المهارة اللي اشتغل عليها.

الملف ده مافيهوش كلام موديل: كل حاجة بتتقرا وتتعد بنفس النتيجة كل مرة.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# العنوان بيتقبل عربي وإنجليزي، وأي مستوى (# أو ## أو ###)
CRITERIA_TITLES = ("completion criteria", "معايير الإنجاز")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*$")
ITEM = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.+?)\s*$")
BOLD = re.compile(r"\*\*(.+?)\*\*")
EVIDENCE_LINE = re.compile(r"^\s*(?:[-*•]\s*)?(\d{1,2})\s*(!?)\s*[:：]\s*(.+?)\s*$")
MAX_EVIDENCE_CHARS = 200


class CompletionError(ValueError):
    pass


def parse_criteria(body: str) -> list[str]:
    """بيطلع شروط الإنجاز من نص المهارة. مفيش قسم = قايمة فاضية."""
    lines = (body or "").splitlines()
    start = None
    level = 0
    for index, line in enumerate(lines):
        match = HEADING.match(line)
        if not match:
            continue
        title = match.group(2).strip().lower()
        if any(wanted in title for wanted in CRITERIA_TITLES):
            start = index + 1
            level = len(match.group(1))
            break
    if start is None:
        return []

    items: list[str] = []
    for line in lines[start:]:
        heading = HEADING.match(line)
        if heading and len(heading.group(1)) <= level:
            break  # قسم تاني بنفس المستوى أو أعلى: المعايير خلصت
        match = ITEM.match(line)
        if not match:
            continue
        item = BOLD.sub(r"\1", match.group(1)).strip()
        if item:
            items.append(item)
    return items


@dataclass
class Entry:
    """معيار واحد ونتيجته."""

    index: int
    criterion: str
    met: bool
    evidence: str = ""

    def line(self) -> str:
        mark = "✅" if self.met else "❌"
        text = f"{mark} {self.index}. {self.criterion}"
        if self.evidence:
            text += f" — {self.evidence}"
        return text

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "criterion": self.criterion,
            "met": self.met,
            "evidence": self.evidence,
        }


@dataclass
class Check:
    """فحص معايير مهارة في دور واحد."""

    skill: str
    entries: list[Entry] = field(default_factory=list)
    chat_id: str = ""
    ts: str = ""

    @property
    def failed(self) -> list[Entry]:
        return [entry for entry in self.entries if not entry.met]

    @property
    def ok(self) -> bool:
        return not self.failed

    def to_dict(self) -> dict:
        return {
            "ts": self.ts,
            "skill": self.skill,
            "chat_id": self.chat_id,
            "ok": self.ok,
            "failed": len(self.failed),
            "criteria": len(self.entries),
            "entries": [entry.to_dict() for entry in self.entries],
        }


def parse_evidence(criteria: list[str], evidence: str) -> tuple[list[Entry], list[int], list[int]]:
    """بيحوّل كلام الموديل لسطور معايير.

    الشكل: سطر لكل معيار، "1: اللي عملته" لو اتحقق، "2!: اللي فشل وليه" لو لأ.
    بيرجع (السطور، أرقام ناقصة، أرقام مش موجودة في المعايير).
    """
    entries: dict[int, Entry] = {}
    unknown: list[int] = []
    for line in (evidence or "").splitlines():
        match = EVIDENCE_LINE.match(line)
        if not match:
            continue
        number = int(match.group(1))
        if number < 1 or number > len(criteria):
            if number not in unknown:
                unknown.append(number)
            continue
        if number in entries:
            continue  # أول سطر هو المعتمد
        text = match.group(3).strip()[:MAX_EVIDENCE_CHARS]
        entries[number] = Entry(
            index=number,
            criterion=criteria[number - 1],
            met=not match.group(2),
            evidence=text,
        )
    missing = [number for number in range(1, len(criteria) + 1) if number not in entries]
    ordered = [entries[number] for number in sorted(entries)]
    return ordered, missing, unknown


def render(check: Check) -> str:
    """البلوك اللي بيرجع للموديل، وبيتحط في التقرير."""
    total = len(check.entries)
    good = total - len(check.failed)
    head = f"معايير الإنجاز — {check.skill} ({good}/{total} تمام)"
    lines = [head, *[entry.line() for entry in check.entries]]
    if check.failed:
        names = "، ".join(str(entry.index) for entry in check.failed)
        lines.append(
            f"\nمش متحقق: {names}. لازم تسميه في تقريرك بنفس اللفظ وتقول ليه، "
            "وممنوع تسلّم تقرير شكله كله تمام وفيه معيار ناقص."
        )
    else:
        lines.append("\nكل المعايير اتحققت. اذكر ده في سطر واحد في تقريرك.")
    return "\n".join(lines)


def failure_lines(check: Check) -> list[str]:
    """سطور جاهزة لطبقة التحقق: كل معيار مش متحقق واسمه."""
    return [
        f"معيار مش متحقق في {check.skill}: {entry.criterion} — {entry.evidence}"
        for entry in check.failed
    ]


def completions_path(settings) -> Path:
    return Path(settings.self_dir) / "completions.jsonl"


def now_stamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


class CompletionLog:
    """سجل كل فحص معايير: ملف سطر لكل فحص في data/self."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else None

    def record(self, check: Check) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(check.to_dict(), ensure_ascii=False) + "\n")
        except OSError:
            pass

    def recent(self, limit: int = 10) -> list[dict]:
        if self.path is None or not self.path.exists():
            return []
        rows: list[dict] = []
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
        except OSError:
            return []
        return rows[-limit:][::-1]

    def stats(self) -> dict:
        rows = self.recent(limit=10_000)
        failed = [row for row in rows if not row.get("ok", True)]
        skills = sorted({str(row.get("skill", "")) for row in rows if row.get("skill")})
        return {"total": len(rows), "failed": len(failed), "skills": skills}


def coverage(settings) -> list[tuple[str, str, int]]:
    """كل مهارة ومعاها عدد معايير الإنجاز: (الاسم، المصدر، العدد)."""
    from .skills import load_skills

    return [
        (skill.name, skill.source, len(skill.criteria))
        for skill in load_skills(settings)
    ]


def skills_without_criteria(settings) -> list[str]:
    return [name for name, _source, count in coverage(settings) if count == 0]
