"""أدوات المهارات: يشوف الفهرس، ويحمّل مهارة كاملة."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..skills import get_skill, load_skills


def register_skills_tools(agent) -> None:
    @agent.tool
    def load_skill(ctx: RunContext[AgentDeps], name: str) -> str:
        """بيحمّل نص مهارة بالاسم. استخدمها لما السؤال من نوع المهارة دي."""
        skill = get_skill(ctx.deps.settings, name)
        if skill is None:
            available = ", ".join(item.name for item in load_skills(ctx.deps.settings)) or "(مفيش)"
            return f"مفيش مهارة اسمها {name}. المتاح: {available}"
        trace = getattr(ctx.deps, "trace", None)
        if trace is not None:
            trace.skill_loaded(skill.name)
        body = f"# {skill.title}\n\n{skill.body}"
        if skill.criteria:
            body += (
                "\n\nقبل أي تقرير أو تسليم: `check_completion` بنفس اسم المهارة "
                f"(`{skill.name}`)، وسطر لكل معيار من {len(skill.criteria)}."
            )
        return body

    @agent.tool
    def list_skills(ctx: RunContext[AgentDeps]) -> str:
        """بيعرض المهارات المتاحة وكل واحدة إمتى تتستخدم."""
        skills = load_skills(ctx.deps.settings)
        if not skills:
            return "مفيش مهارات."
        return "\n".join(f"- {skill.name}: {skill.title} — {skill.when}" for skill in skills)
