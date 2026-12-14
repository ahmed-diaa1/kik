"""أدوات الذاكرة الدائمة."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps


def register_memory_tools(agent) -> None:
    @agent.tool
    def remember(ctx: RunContext[AgentDeps], text: str, tag: str = "notes") -> str:
        """يكتب ملاحظة دائمة في الذاكرة (ملف Markdown + commit في git).

        استخدمها لأي حاجة مهمة عن صاحبك، أو قرار، أو درس اتعلمته.
        """
        try:
            path = ctx.deps.memory.remember(text, tag=tag)
        except Exception as exc:  # noqa: BLE001
            return f"مش قادر أكتب في الذاكرة: {exc}"
        return f"اتحفظت في الذاكرة: {path.name}"

    @agent.tool
    def recall(ctx: RunContext[AgentDeps], query: str, limit: int = 5) -> str:
        """يدوّر في الذاكرة ويرجع أقرب الملاحظات."""
        hits = ctx.deps.memory.recall(query, limit=max(1, min(int(limit or 5), 20)))
        if not hits:
            return "مفيش حاجة في الذاكرة عن الموضوع ده."
        return "\n\n".join(f"### {hit['file']}\n{hit['excerpt']}" for hit in hits)

    @agent.tool
    def memory_index(ctx: RunContext[AgentDeps]) -> str:
        """يعرض فهرس الذاكرة (آخر الملاحظات المكتوبة)."""
        return ctx.deps.memory.index_text()
