"""أدوات الكشّاف والبحث الواسع: بتقترح، ومابتركبش حاجة."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps


def register_scout_tools(agent) -> None:
    @agent.tool
    def scout_github(ctx: RunContext[AgentDeps], topic: str = "") -> str:
        """يدور على حاجة ناقصة عندك في GitHub والتوثيق الرسمي، ويقترح بس.

        من غير topic: الفجوات المعروفة (ذاكرة دلالية، PDF، OCR عربي، متصفح،
        تواريخ بالكلام، موديل محلي). بـ topic: الموضوع ده بالتحديد.
        """
        scout = ctx.deps.scout
        if scout is None:
            return "الكشّاف مش متاح في الوضع الحالي."

        clean = (topic or "").strip()
        if not clean:
            ok, text = scout.run()
            return text

        found, problems = scout.search_all(clean)
        if not found:
            return "مفيش نتايج. " + (" | ".join(problems) if problems else "")
        lines = [f"مرشحين لـ \"{clean}\" (مصدر رسمي + ترخيص + تقييم من 100):"]
        for item in found[:3]:
            lines.append(
                f"- [{item.label}] {item.full_name} — تقييم {item.score}، ترخيص {item.license}\n"
                f"  المصدر: {item.official or item.url}\n  {item.description[:120]}"
            )
        lines.append("مش هسطّب حاجة لوحدي: التسطيب قرار صاحبك.")
        if problems:
            lines.append("ماحصلش: " + " | ".join(problems))
        return "\n".join(lines)

    @agent.tool
    def research_sources(ctx: RunContext[AgentDeps], topic: str) -> str:
        """بحث واسع في أكتر من مصدر رسمي لمهمة، وبيرجع مين اتستخدم.

        بيستخدم GitHub والتوثيق الرسمي وHugging Face وnpm وarXiv وHacker News،
        وكل سطر مكتوب جانبه مصدره. استخدمها بدل ما تعتمد على أول نتيجة.
        """
        scout = ctx.deps.scout
        if scout is None:
            return "الكشّاف مش متاح في الوضع الحالي."
        return scout.research(topic)
