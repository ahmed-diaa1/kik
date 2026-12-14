"""أدوات المتابعة: يسأل صاحبه، ويسجل إنه مستني رد."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..followups import ask_owner


def register_followup_tools(agent) -> None:
    @agent.tool
    def ask_owner_and_wait(ctx: RunContext[AgentDeps], question: str, minutes: int = 180) -> str:
        """بيبعت سؤال لصاحبه على تليجرام ويسجله متابعة. لو مردش، هيفكره مرة واحدة بعد minutes."""
        ok, message = ask_owner(ctx.deps.settings, ctx.deps.db, question, minutes)
        return message if ok else f"مش اتبعت: {message}"
