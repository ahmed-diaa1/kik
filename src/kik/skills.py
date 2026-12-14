"""المهارات: ملفات إجراءات كيك بيحمّلها لما الموقف يحتاجها.

الفكرة: الموديل مش محتاج يعرف كل حاجة كل مرة. في البرومبت بيشوف فهرس
صغير (اسم + إمتى يستخدمها)، ولما الموقف يستدعي، بيحمّل الملف كامل بأداة
`load_skill`. كده كل مهارة جديدة = ملف ماركداون، مش كود جديد.

مهارات النسخة دي في `skills/` (عامة، بتتوزع مع البرنامج).
مهارات صاحبه في `data/personal/skills/` (بتاعته، مش بتتوزع، وبتغلب اللي زيها).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .completion import parse_criteria
from .config import Settings

FRONT = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)
MAX_BODY_CHARS = 12_000


class SkillError(ValueError):
    pass


@dataclass
class Skill:
    name: str
    title: str
    when: str
    body: str
    source: str = "shipped"  # shipped | personal
    # شروط الإنجاز اللي كيك بيفحصها قبل ما يسلّم شغل المهارة دي
    criteria: tuple[str, ...] = ()

    def index_line(self) -> str:
        return f"- {self.name}: {self.title} — {self.when}"

    def criteria_text(self) -> str:
        """الشروط مرقّمة، جاهزة تتحط في البرومبت أو في رسالة."""
        if not self.criteria:
            return ""
        return "\n".join(
            f"{number}. {item}" for number, item in enumerate(self.criteria, start=1)
        )


def parse_skill(path: Path, source: str = "shipped") -> Skill:
    text = path.read_text(encoding="utf-8")
    match = FRONT.match(text)
    if not match:
        raise SkillError(f"{path.name}: مفيش هيدر (---) فوق الملف")
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip().lower()] = value.strip()
    name = (meta.get("name") or path.stem).strip()
    full_body = match.group(2).strip()
    if not full_body:
        raise SkillError(f"{path.name}: الملف فاضي من المحتوى")
    return Skill(
        name=name,
        title=meta.get("title", name),
        when=meta.get("when", ""),
        body=full_body[:MAX_BODY_CHARS],
        source=source,
        criteria=tuple(parse_criteria(full_body)),
    )


def _load_dir(directory: Path, source: str) -> list[Skill]:
    if not directory.exists():
        return []
    skills = []
    for path in sorted(directory.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        try:
            skills.append(parse_skill(path, source))
        except SkillError:
            continue
    return skills


def load_skills(settings: Settings) -> list[Skill]:
    """المهارات المتاحة: اللي اتوزعت + مهارات صاحبه، ومهارته بتغلب."""
    shipped = _load_dir(settings.repo_root / "skills", "shipped")
    personal = _load_dir(settings.data_dir / "personal" / "skills", "personal")
    merged: dict[str, Skill] = {skill.name: skill for skill in shipped}
    for skill in personal:
        merged[skill.name] = skill
    return sorted(merged.values(), key=lambda skill: skill.name)


def get_skill(settings: Settings, name: str) -> Skill | None:
    wanted = (name or "").strip().lower()
    for skill in load_skills(settings):
        if skill.name.lower() == wanted:
            return skill
    return None


def index_text(settings: Settings) -> str:
    """الفهرس اللي بيتحط في البرومبت: أسماء بس، مش المحتوى كله."""
    skills = load_skills(settings)
    if not skills:
        return "مفيش مهارات محمّلة."
    lines = [skill.index_line() for skill in skills]
    return (
        "دي مهاراتي: إجراءات مكتوبة بشغّلها لما الموقف يستدعيها بأداة `load_skill`.\n"
        "متحمّلش مهارة إلا لو السؤال فعلاً من نوعها.\n"
        "كل مهارة فيها قسم معايير إنجاز: قبل أي تقرير أفحصه بـ`check_completion`.\n"
        + "\n".join(lines)
    )
