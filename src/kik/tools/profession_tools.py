"""أدوات المهنة: ملفه المهني وقاعدة العمق."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..profession import format_profile, update


def register_profession_tools(agent) -> None:
    @agent.tool
    def my_profession(ctx: RunContext[AgentDeps]) -> str:
        """ملف مهنة صاحب الحساب اللي اتبنى من كلامه."""
        return format_profile(ctx.deps.settings)

    @agent.tool
    def set_my_profession(
        ctx: RunContext[AgentDeps],
        role: str = "",
        domain: str = "",
        level: str = "",
        archetype: str = "",
        tools: str = "",
        goals: str = "",
    ) -> str:
        """يسجّل مهنته ومجاله ومستواه (وقيم اختيارية: أدوات، أهداف)."""
        profession = update(
            ctx.deps.settings,
            role=role,
            domain=domain,
            level=level,
            archetype=archetype,
            tools=tools,
            goals=goals,
        )
        return "اتسجل: " + profession.label() + "\n" + format_profile(ctx.deps.settings)
