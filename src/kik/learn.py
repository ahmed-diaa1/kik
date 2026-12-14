"""التعلّم الذاتي: كيك يبحث عن موضوع، يلخّص اللي فهمه، ويكتبه مهارة لنفسه.

قواعد الأمان (مش نصائح في البرومبت — قيود في الكود):
- المهارة الجديدة بتتكتب **ملف جديد** في `data/personal/skills/_pending/`.
- لو فيه مهارة بنفس الاسم: الجديدة تروح `_pending` كمان، والقديمة ماتلمسش.
- مفيش أي مسار في الملف ده بيكتب في `prompts/` ولا في المهارات الموزّعة.
- المهارة مش بتشتغل غير لما صاحبه يوافق بأمر صريح (`learn approve`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import Settings

SLUG = re.compile(r"[^a-z0-9]+")
MAX_BODY = 8_000

RESEARCH_INSTRUCTIONS = (
    "انت بتتعلم حاجة جديدة عشان تفتكرها بعدين. ابحث في الويب عن الموضوع المطلوب، "
    "وقرأ من أكتر من مصدر لو متاح. بعدين اكتب ملاحظات عملية بس: خطوات، أرقام، "
    "أخطاء شائعة. من غير مقدمات ولا كلام إنك بتتعلم. لو المصادر اختلفت، اكتب "
    "الاختلاف. اللي مش متأكد منه قول إنه مش متأكد."
)


@dataclass
class Learned:
    name: str
    title: str
    path: Path
    status: str  # pending | replaced-by-pending

    def message(self) -> str:
        if self.status == "pending":
            return (
                f"اتعلمت «{self.title}» وكتبتها مهارة جديدة في {self.path.name}. "
                "لسه مش شغالة: راجعها بـ`python run.py learn approve "
                f"{self.name}` عشان أستخدمها."
            )
        return (
            f"فيه مهارة اسمها {self.name} موجودة أصلاً، فالجديدة اتكتبت جنبها في "
            f"{self.path.name} ومالمستش القديمة. راجعها قبل ما توافق."
        )


def slugify(topic: str) -> str:
    ascii_part = SLUG.sub("-", (topic or "").strip().lower()).strip("-")
    if not ascii_part:
        ascii_part = "skill-" + str(abs(hash(topic)) % 10000)
    return ascii_part[:40]


def pending_dir(settings: Settings) -> Path:
    return settings.data_dir / "personal" / "skills" / "_pending"


def skills_dir(settings: Settings) -> Path:
    return settings.data_dir / "personal" / "skills"


FRONTMATTER = re.compile(r"^---\s*\n.*?\n---\s*\n?", re.DOTALL)


def _frontmatter(name: str, title: str, when: str, source: str, kind: str = "skill", origin: str = "") -> str:
    stamp = datetime.now().strftime("%Y-%m-%d")
    lines = [
        "---\n",
        f"name: {name}\n",
        f"title: {title}\n",
        f"when: {when}\n",
        f"learned: {stamp}\n",
        f"source: {source}\n",
        f"kind: {kind}\n",
    ]
    if origin:
        lines.append(f"origin: {origin}\n")
    lines.append("---\n\n")
    return "".join(lines)


def kind_of(path: Path) -> str:
    """نوع الملاحظة من الهيدر: skill (افتراضي) أو source-note."""
    text = path.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"(?m)^kind:\s*(\S+)\s*$", text)
    return (match.group(1) if match else "skill").strip()


def body_of(path: Path) -> str:
    """الملف من غير الهيدر."""
    text = path.read_text(encoding="utf-8", errors="replace")
    return FRONTMATTER.sub("", text, count=1).strip()


def write_learned(
    settings: Settings,
    topic: str,
    body: str,
    source: str = "research",
    kind: str = "skill",
    origin: str = "",
) -> Learned:
    """بيكتب المهارة في _pending. مفيش استبدال صامت لأي مهارة موجودة."""
    text = (body or "").strip()
    if len(text) < 80:
        raise ValueError("الملخص قصير أوي، مش مهارة.")
    name = slugify(topic)
    title = (topic or name).strip()[:80]
    when = f"لما الموضوع يخص {title}"

    pending = pending_dir(settings)
    pending.mkdir(parents=True, exist_ok=True)
    skills_dir(settings).mkdir(parents=True, exist_ok=True)

    target = pending / f"{name}.md"
    status = "pending"
    if (skills_dir(settings) / f"{name}.md").exists() or target.exists():
        target = pending / f"{name}-{datetime.now().strftime('%H%M%S')}.md"
        status = "replaced-by-pending"

    target.write_text(
        _frontmatter(name, title, when, source, kind=kind, origin=origin) + text[:MAX_BODY] + "\n",
        encoding="utf-8",
    )
    return Learned(name=name, title=title, path=target, status=status)


def learn_topic(settings: Settings, topic: str, deps=None, build_agent=None) -> Learned:
    """بيبحث ويكتب المهارة. الموديل بيجيله من نفس إعدادات كيك."""
    from .agent_factory import default_model

    if build_agent is not None:
        agent = build_agent()
    else:
        from pydantic_ai import Agent

        from .tools.web import register_web_tools

        agent = Agent(
            default_model(settings),
            deps_type=type(deps),
            instructions=RESEARCH_INSTRUCTIONS,
            retries=1,
            name="learner",
        )
        register_web_tools(agent)

    prompt = (
        f"اتعلم الموضوع ده: {topic}\n"
        "اكتب ملاحظات عملية بصيغة ماركداون: خطوات مرتبة، أرقام لو فيه، وأخطاء شائعة."
    )
    run = getattr(agent, "run_sync", None)
    output = str(run(prompt, deps=deps).output) if run is not None else str(agent(prompt))
    return write_learned(settings, topic, output)


def list_pending(settings: Settings) -> list[Path]:
    directory = pending_dir(settings)
    if not directory.exists():
        return []
    return sorted(directory.glob("*.md"))


def approve(settings: Settings, name: str) -> tuple[bool, str]:
    """موافقة صريحة: المهارة تتنقل من _pending لمهارات صاحبه."""
    directory = pending_dir(settings)
    candidates = [path for path in directory.glob("*.md") if path.stem == name or path.stem.startswith(f"{name}-")]
    if not candidates:
        return False, f"مفيش مهارة مستنية اسمها {name}."
    source = candidates[0]
    if kind_of(source) == "source-note":
        return _approve_note(settings, source)
    target = skills_dir(settings) / f"{source.stem}.md"
    target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    source.unlink()
    return True, f"اتفعّلت: {target.name}. كيك هيشوفها من الرد الجاي."


def _approve_note(settings: Settings, source: Path) -> tuple[bool, str]:
    """ملاحظة مصدر: بتتحفظ في الذاكرة، مش في المهارات — دي معرفة مش إجراء."""
    from .memory import MemoryStore

    body = body_of(source)
    if body.startswith("# "):
        first, _, rest = body.partition("\n")
        body = first[2:].strip() + "\n" + rest
    path = MemoryStore(settings.memory_dir).remember(body, tag="source")
    source.unlink()
    return True, f"اتحفظت في الذاكرة: {path.name}. كيك هيلاقيها في البحث من دلوقتي."


def reject(settings: Settings, name: str) -> tuple[bool, str]:
    directory = pending_dir(settings)
    candidates = [path for path in directory.glob("*.md") if path.stem == name or path.stem.startswith(f"{name}-")]
    if not candidates:
        return False, f"مفيش مهارة مستنية اسمها {name}."
    candidates[0].unlink()
    return True, "اتشالت."
