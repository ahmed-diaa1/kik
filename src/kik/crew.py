"""فريق بأدوار: باحث ← كاتب ← مراجع، ورا بعض بدل وكيل واحد.

كل دور وكيل لوحده، شغله بيمشي للدور اللي بعده كنص. آخر دور هو اللي
بيرجع الإجابة النهائية، فالمستخدم بيشوف نسخة اتراجعت مش مسودة.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .config import Settings

RESEARCHER = "باحث"
WRITER = "كاتب"
REVIEWER = "مراجع"


@dataclass
class Role:
    name: str
    title: str
    instructions: str
    tools: str = "none"  # none | research


@dataclass
class CrewResult:
    task: str
    steps: list[tuple[str, str]] = field(default_factory=list)

    @property
    def final(self) -> str:
        return self.steps[-1][1] if self.steps else ""

    def format(self) -> str:
        lines = [f"المهمة: {self.task}"]
        for name, output in self.steps:
            lines.append(f"\n== {name} ==\n{output}")
        return "\n".join(lines)


DEFAULT_ROLES = (
    Role(
        name=RESEARCHER,
        title="باحث",
        instructions=(
            "انت الباحث. جمع الحقائق المطلوبة من أدواتك (ويب وملفات) واكتبها كنقط، "
            "وكل حقيقة جنبها مصدرها لو متاح. مفيش رأي ولا صياغة هنا."
        ),
        tools="research",
    ),
    Role(
        name=WRITER,
        title="كاتب",
        instructions=(
            "انت الكاتب. خد بحث اللي قبلك واكتب منه إجابة كاملة بلغة صاحبك: "
            "مباشرة، بالمصري، من غير حشو. استخدم الحقائق اللي في البحث بس."
        ),
    ),
    Role(
        name=REVIEWER,
        title="مراجع",
        instructions=(
            "انت المراجع. راجع النص: حقائق غلط، تناقض، حشو، أو كلام مش مدعوم. "
            "طلّع النسخة النهائية المعدّلة بس، من غير تعليق على المراجعة نفسها."
        ),
    ),
)


def run_crew(
    settings: Settings,
    task: str,
    deps,
    roles: tuple[Role, ...] = DEFAULT_ROLES,
    build_agent: Callable[[Role], object] | None = None,
) -> CrewResult:
    """بيمشي الأدوار بالترتيب وبيرجع شغل كل دور + النتيجة النهائية."""
    from .agent_factory import default_model

    result = CrewResult(task=task)
    previous = ""
    previous_name = ""
    for role in roles:
        if build_agent is not None:
            agent = build_agent(role)
        else:
            from pydantic_ai import Agent

            from .agent_factory import register_all

            agent = Agent(
                default_model(settings),
                deps_type=type(deps),
                instructions=role.instructions,
                retries=1,
                name=role.name,
            )
            if role.tools == "research":
                register_all(agent)

        prompt = f"المهمة: {task}"
        if previous:
            prompt += f"\n\nشغل {previous_name}:\n{previous}\n\nدورك انت ({role.title})."
        run = getattr(agent, "run_sync", None)
        if run is None:
            output = str(agent(prompt))
        else:
            output = str(run(prompt, deps=deps).output)
        result.steps.append((role.name, output))
        previous, previous_name = output, role.name
    return result
