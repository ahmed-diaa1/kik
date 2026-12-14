"""أدوات الجدول: يحفظ جدول المحاضرات ويفكّره."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..timetable import next_class, parse_entries, store


def register_timetable_tools(agent) -> None:
    @agent.tool
    def save_timetable(ctx: RunContext[AgentDeps], schedule: str) -> str:
        """يحفظ جدول المحاضرات. JSON أو سطور: 'السبت 10:00-11:30 شبكات في قاعة 4'."""
        entries = parse_entries(schedule)
        if not entries:
            return (
                "مش قادر أقرا الجدول. ابعته بصيغة سطر لكل محاضرة، مثال: "
                "السبت 10:00-11:30 شبكات في قاعة 4"
            )
        table = store(ctx.deps.settings)
        count = table.replace(entries)
        return f"حفظت {count} محاضرة.\n" + table.format()

    @agent.tool
    def my_timetable(ctx: RunContext[AgentDeps]) -> str:
        """الجدول المحفوظ."""
        return store(ctx.deps.settings).format()

    @agent.tool
    def next_class_info(ctx: RunContext[AgentDeps]) -> str:
        """أقرب محاضرة جاية ووقتها."""
        from datetime import datetime

        entries = store(ctx.deps.settings).all()
        if not entries:
            return "مفيش جدول محفوظ، فمش عارف أقرب محاضرة."
        found = next_class(entries, datetime.now())
        if found is None:
            return "مفيش محاضرات جاية في الأسبوع ده."
        entry, moment = found
        left = moment - datetime.now()
        hours, minutes = divmod(int(left.total_seconds() // 60), 60)
        place = f" في {entry.place}" if entry.place else ""
        return (
            f"أقرب محاضرة: {entry.course}{place} — {entry.day_name} {entry.start} "
            f"(بعد {hours} ساعة و{minutes} دقيقة)"
        )
