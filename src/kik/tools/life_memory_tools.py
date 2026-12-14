"""أدوات الذاكرة: حياة وشغل، تصحيح بيثبت، واسترجاع أمين."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..life_memory import LifeMemory


def register_life_memory_tools(agent) -> None:
    @agent.tool
    def remember_life(ctx: RunContext[AgentDeps], text: str, people: list[str] | None = None) -> str:
        """يحفظ حاجة عن حياة صاحبه: ناس، مشاكل، مواعيد، تفاصيل صغيرة.

        ده مش شغل جاري — ده اللي بيفضل.
        """
        ok, message = LifeMemory(ctx.deps.settings).add(
            "life", text, source="محادثة", people=people or []
        )
        return message

    @agent.tool
    def remember_task(ctx: RunContext[AgentDeps], text: str, source: str = "") -> str:
        """يحفظ شغل جاري أو قرار أو وعد، في ذاكرة الشغل (منفصلة عن الحياة)."""
        ok, message = LifeMemory(ctx.deps.settings).add("tasks", text, source=source)
        return message

    @agent.tool
    def recall_memory(ctx: RunContext[AgentDeps], query: str, kind: str = "") -> str:
        """يدور في الذاكرة بالمعنى (كلمات + مرادفات) وبيرجع المصدر.

        لو مفيش حاجة: بيقول "مش فاكر" بدل ما يخترع.
        """
        memory = LifeMemory(ctx.deps.settings)
        ok, entries = memory.recall(query, kind=kind or None)
        return memory.format(entries, query)

    @agent.tool
    def memory_browser(ctx: RunContext[AgentDeps], kind: str = "") -> str:
        """يعرض الذاكرة كلها (حياة/شغل) بأرقام الإدخالات، عشان يشيل أو يصحح."""
        return LifeMemory(ctx.deps.settings).browser(kind or None)

    @agent.tool
    def memory_correct(
        ctx: RunContext[AgentDeps], entry_id: str, corrected_text: str = "", reason: str = ""
    ) -> str:
        """"ده غلط": الإدخال الغلط بيتعلم إنه متلغي ومابيرجعش في الاسترجاع."""
        ok, message = LifeMemory(ctx.deps.settings).correct(entry_id, corrected_text, reason)
        return message

    @agent.tool
    def memory_forget(ctx: RunContext[AgentDeps], entry_id: str) -> str:
        """"انسى ده": الإدخال بيتشال من الذاكرة."""
        ok, message = LifeMemory(ctx.deps.settings).forget(entry_id)
        return message
