"""أدوات الصرف: سقف يومي صلب."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..spend import ledger


def register_spend_tools(agent) -> None:
    @agent.tool
    def spend_status(ctx: RunContext[AgentDeps]) -> str:
        """سقف الصرف النهارده، اللي اتصرف، واللي فاضل."""
        return ledger(ctx.deps.settings).report()

    @agent.tool
    def spend_check(ctx: RunContext[AgentDeps], amount: float, purpose: str = "") -> str:
        """يفحص مبلغ قبل أي صرف: مسموح ولا مرفوض، وليه."""
        ok, message = ledger(ctx.deps.settings).check(amount, purpose=purpose)
        return ("ينفع: " if ok else "مرفوض: ") + message

    @agent.tool
    def spend_record(ctx: RunContext[AgentDeps], amount: float, purpose: str) -> str:
        """يسجل صرف حصل فعلاً بعد فحص السقف (بيرفض لو تعدّى السقف)."""
        ok, message = ledger(ctx.deps.settings).spend(amount, purpose)
        return message
