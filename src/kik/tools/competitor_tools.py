"""أدوات مراقبة المنافسين."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..competitor import add, check_all, format_watches, remove


def register_competitor_tools(agent) -> None:
    @agent.tool
    def watch_competitor(ctx: RunContext[AgentDeps], url: str, title: str = "", keywords: str = "") -> str:
        """يضيف صفحة منافس للمراقبة (لينك + اسم، وكلمات اختيارية)."""
        ok, message = add(ctx.deps.settings, url, name=title, keywords=keywords)
        return message

    @agent.tool
    def list_competitors(ctx: RunContext[AgentDeps]) -> str:
        """الصفحات اللي بتراقبها."""
        return format_watches(ctx.deps.settings)

    @agent.tool
    def check_competitors(ctx: RunContext[AgentDeps]) -> str:
        """يفحص الصفحات دلوقتي ويقول إيه اللي اتغير (محتاج نت)."""
        report, _ = check_all(ctx.deps.settings)
        return report

    @agent.tool
    def unwatch_competitor(ctx: RunContext[AgentDeps], name_or_url: str) -> str:
        """يشيل صفحة من المراقبة."""
        _, message = remove(ctx.deps.settings, name_or_url)
        return message
