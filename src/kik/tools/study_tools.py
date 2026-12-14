"""أدوات المذاكرة: كروت وتكرار متباعد."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..study import cards_from_document, format_due, store


def register_study_tools(agent) -> None:
    @agent.tool
    def study_add_card(ctx: RunContext[AgentDeps], front: str, back: str, deck: str = "عام") -> str:
        """يضيف كارت مذاكرة (سؤال وإجابة)."""
        try:
            card_id = store(ctx.deps.settings).add(deck, front, back)
        except ValueError as exc:
            return f"مش هينفع: {exc}"
        return f"اتضاف كارت رقم {card_id} في {deck}."

    @agent.tool
    def study_make_cards(ctx: RunContext[AgentDeps], document: str, deck: str = "", count: int = 8) -> str:
        """يعمل كروت من ملف مفهرس عند صاحبك (PDF/DOCX/نص)."""
        added, message = cards_from_document(
            ctx.deps.settings, document, deck=deck, limit=max(1, min(count, 30))
        )
        return message

    @agent.tool
    def study_due(ctx: RunContext[AgentDeps], limit: int = 10) -> str:
        """الكروت المستحقة دلوقتي."""
        cards = store(ctx.deps.settings).due(limit=max(1, min(limit, 30)))
        return format_due(cards)

    @agent.tool
    def study_grade(ctx: RunContext[AgentDeps], card_id: int, grade: str) -> str:
        """يقيّم كارت بعد ما صاحبك يجاوب: again / hard / good / easy."""
        _, message = store(ctx.deps.settings).review(card_id, grade)
        return message

    @agent.tool
    def study_stats(ctx: RunContext[AgentDeps]) -> str:
        """إحصائيات المذاكرة."""
        stats = store(ctx.deps.settings).stats()
        if not stats["total"]:
            return "مفيش كروت لسه. ابدأ بكارت أو من ملف مفهرس."
        decks = "، ".join(f"{name}: {count}" for name, count in stats["decks"].items())
        return (
            f"إجمالي {stats['total']} كارت، مستحق {stats['due']}، "
            f"أخطاء متكررة {stats['lapses']}.\nالدكوك: {decks}"
        )
