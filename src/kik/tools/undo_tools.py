"""أدوات الرجوع: يرجّع آخر تعديل عمله بنفسه."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..undo import format_log, undo_last


def register_undo_tools(agent) -> None:
    @agent.tool
    def undo_last_action(ctx: RunContext[AgentDeps]) -> str:
        """يرجّع آخر تعديل عمله الكيك (ملف، قيد دفتر، كارت، إدخال ذاكرة)."""
        ok, message = undo_last(ctx.deps.settings)
        return message

    @agent.tool
    def undo_history(ctx: RunContext[AgentDeps]) -> str:
        """آخر التعديلات القابلة للرجوع."""
        return format_log(ctx.deps.settings)
