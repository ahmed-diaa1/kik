"""قراءة الإجراءات المستنية موافقة. الموافقة نفسها مش أداة: بتيجي من صاحب البوت."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..approvals import format_pending
from ..deps import AgentDeps


def register_approval_tools(agent) -> None:
    @agent.tool
    def list_pending_actions(ctx: RunContext[AgentDeps]) -> str:
        """يعرض الإجراءات اللي مستنية موافقة صاحبك (إيميلات، مواعيد، شراء)."""
        return format_pending(ctx.deps.db.list_pending())
