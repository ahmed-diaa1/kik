"""أداة الفحص الذاتي: كيك بيقرا ردّه قبل ما يسلّمه."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..quality import QualityGuard, quality_path


def register_quality_tools(agent) -> None:
    @agent.tool
    def check_my_output(ctx: RunContext[AgentDeps], text: str) -> str:
        """يفحص اللي كتبته قبل ما تسلّمه: قالب؟ كلام عام؟ مفيش تفاصيل؟

        بيرجع "عدّى" أو قايمة المشاكل اللي لازم تصلحها قبل التسليم.
        """
        guard = QualityGuard(quality_path(ctx.deps.settings))
        issues = guard.check(text)
        if not issues:
            return "عدّى: شكل الكلام شغل مخصوص للطلب ده."
        return "لازم تصلح قبل التسليم:\n" + "\n".join(f"- {issue}" for issue in issues)
