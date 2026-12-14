"""أدوات المجدول: جوبات بتتكرر وتبعت رسالة في وقتها."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..scheduler import format_jobs


def register_schedule_tools(agent) -> None:
    @agent.tool
    def schedule_job(
        ctx: RunContext[AgentDeps],
        name: str,
        prompt: str,
        every_minutes: int | None = None,
        cron: str | None = None,
    ) -> str:
        """يعمل جوب متكرر. كل مرة يضرب، الوكيل بياخد prompt وينفذه ويبعت النتيجة لصاحبك.

        every_minutes: كل كام دقيقة. أو cron: "دقيقة ساعة يوم شهر يوم-الأسبوع" (5 خانات).
        """
        if ctx.deps.scheduler is None:
            return "المجدول مش شغال في الوضع الحالي."
        try:
            job = ctx.deps.scheduler.add(
                name=name,
                prompt=prompt,
                chat_id=ctx.deps.chat_id,
                cron=cron,
                every_minutes=every_minutes,
            )
        except Exception as exc:  # noqa: BLE001
            return f"مش قادر أضيف الجوب: {exc}"
        return (
            f"اتضاف جوب {job['id']} | {job['name']} | {job['schedule']} | "
            f"أول ضربة: {job.get('next_run') or 'بعد ما المجدول يبدأ'}"
        )

    @agent.tool
    def list_jobs(ctx: RunContext[AgentDeps]) -> str:
        """يعرض الجوبات المتكررة المسجلة."""
        if ctx.deps.scheduler is None:
            return "المجدول مش شغال في الوضع الحالي."
        return format_jobs(ctx.deps.scheduler.list())

    @agent.tool
    def cancel_job(ctx: RunContext[AgentDeps], job_id: str) -> str:
        """يقفل جوب بالـ id بتاعه."""
        if ctx.deps.scheduler is None:
            return "المجدول مش شغال في الوضع الحالي."
        ok = ctx.deps.scheduler.remove((job_id or "").strip())
        return f"اتقفل: {job_id}" if ok else f"مفيش جوب بالـ id ده: {job_id}"
