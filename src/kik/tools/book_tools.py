"""أدوات دفتر الشغل: بيع، مصروف، مخزون، وتقرير."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..ledger_book import book, format_presets, period_bounds


def register_book_tools(agent) -> None:
    @agent.tool
    def book_presets(ctx: RunContext[AgentDeps]) -> str:
        """القوالب المتاحة لدفتر الشغل (دواجن، محل، خدمات، زرع...)."""
        return format_presets(ctx.deps.settings)

    @agent.tool
    def book_use_preset(ctx: RunContext[AgentDeps], preset: str) -> str:
        """يظبط الدفتر على قالب معيّن (أسماء ووحدات، مش أرقام)."""
        ok, message = book(ctx.deps.settings).use_preset(preset, ctx.deps.settings)
        return message

    @agent.tool
    def book_sale(
        ctx: RunContext[AgentDeps],
        item: str,
        amount: float = 0,
        qty: float = 0,
        unit: str = "",
        day: str = "",
        party: str = "",
    ) -> str:
        """يسجل عملية بيع (دخل). لو المبلغ مش معروف: كمية × سعر."""
        try:
            entry_id = book(ctx.deps.settings).add(
                "sale", item, qty=qty, unit=unit, amount=amount or None, day=day, party=party
            )
        except ValueError as exc:
            return f"مش هينفع: {exc}"
        from ..undo import record_book

        record_book(ctx.deps.settings, entry_id)
        return f"اتسجل بيع #{entry_id}: {item}" + (f" بـ{amount:g}" if amount else "")

    @agent.tool
    def book_expense(
        ctx: RunContext[AgentDeps],
        item: str,
        amount: float = 0,
        qty: float = 0,
        unit: str = "",
        day: str = "",
        note: str = "",
    ) -> str:
        """يسجل مصروف (خرج)."""
        try:
            entry_id = book(ctx.deps.settings).add(
                "expense", item, qty=qty, unit=unit, amount=amount or None, day=day, note=note
            )
        except ValueError as exc:
            return f"مش هينفع: {exc}"
        from ..undo import record_book

        record_book(ctx.deps.settings, entry_id)
        return f"اتسجل مصروف #{entry_id}: {item}" + (f" بـ{amount:g}" if amount else "")

    @agent.tool
    def book_stock(ctx: RunContext[AgentDeps], item: str, qty: float, unit: str = "") -> str:
        """يضيف كمية للمخزون."""
        entry_id = book(ctx.deps.settings).add("stock", item, qty=qty, unit=unit)
        return f"اتضاف للمخزون #{entry_id}: {item} {qty:g} {unit}".strip()

    @agent.tool
    def book_metric(ctx: RunContext[AgentDeps], item: str, value: float, unit: str = "") -> str:
        """يسجل قياس (نافق، وزن، إنتاج...) من غير فلوس."""
        entry_id = book(ctx.deps.settings).add("metric", item, qty=value, unit=unit)
        return f"اتسجل قياس #{entry_id}: {item} {value:g} {unit}".strip()

    @agent.tool
    def book_report(ctx: RunContext[AgentDeps], period: str = "الشهر") -> str:
        """تقرير الدفتر: دخل، مصروف، صافي، هامش، أعلى الأصناف، والمخزون."""
        start, end = period_bounds(period)
        return book(ctx.deps.settings).report(start, end, ctx.deps.settings)
