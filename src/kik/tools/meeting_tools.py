"""أدوات الاجتماعات: الانضمام بيستنى موافقة صاحبه، والباقي قراءة."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..approvals import request_action
from ..deps import AgentDeps
from ..meetings import ANNOUNCEMENT, MeetingBot, detect_platform, looks_like_meeting_url


def register_meeting_tools(agent) -> None:
    @agent.tool
    def join_meeting(ctx: RunContext[AgentDeps], url: str, minutes: int = 60) -> str:
        """يدخل اجتماع (Meet/Zoom/Teams) باسم كيك، يعلن إنه بيسجل، ويسجل.

        الانضمام بيوصل لناس تانية، فمابيحصلش غير بعد /confirm من صاحبك.
        """
        clean = (url or "").strip()
        if not looks_like_meeting_url(clean):
            return "اللينك ده مش لينك اجتماع أعرفه (Google Meet / Zoom / Teams)."
        pending_id = request_action(
            ctx.deps.db,
            "meeting_join",
            ctx.deps.chat_id,
            f"دخول اجتماع {detect_platform(clean)} وتسجيله: {clean}",
            {"url": clean, "minutes": max(1, min(int(minutes or 60), 240))},
        )
        return (
            f"سجلت إجراء {pending_id}. لو موافق، اكتب: /confirm {pending_id}\n"
            f"أول ما أدخل هقول في الشات: \"{ANNOUNCEMENT}\"\n"
            "الإعلان ده مش إعداد — لو ماقدرتش أقوله، بخرج ومابسجلش."
        )

    @agent.tool
    def meeting_status(ctx: RunContext[AgentDeps]) -> str:
        """حالة الاجتماع الشغال دلوقتي."""
        return MeetingBot(ctx.deps.settings).status()

    @agent.tool
    def stop_meeting(ctx: RunContext[AgentDeps]) -> str:
        """يخرج من الاجتماع ويوقف التسجيل."""
        ok, message = MeetingBot(ctx.deps.settings).stop()
        return message

    @agent.tool
    def meeting_summary(ctx: RunContext[AgentDeps], meeting_id: str = "") -> str:
        """يفرّغ تسجيل الاجتماع ويكتب ملخص: مين قال إيه، الحضور، والقرارات."""
        ok, message = MeetingBot(ctx.deps.settings).finish(meeting_id)
        return message
