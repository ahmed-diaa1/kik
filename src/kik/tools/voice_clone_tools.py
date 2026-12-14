"""أدوات الصوت الشخصي: بروفايل من تسجيله، ونطق شغله هو."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..voice_clone import create_profile, meeting_speak_refusal, profile_summary, speak


def register_voice_clone_tools(agent) -> None:
    @agent.tool
    def voice_profile(ctx: RunContext[AgentDeps], sample_path: str, consent: bool = False) -> str:
        """يبني بروفايل صوت من تسجيل قصير لصاحبه (10-30 ثانية).

        محتاج موافقة صريحة إن الصوت صوته وإن الاستخدام لشغله هو بس.
        """
        ok, message = create_profile(ctx.deps.settings, sample_path, consent=consent)
        return message

    @agent.tool
    def speak_in_my_voice(ctx: RunContext[AgentDeps], text: str) -> str:
        """ينطق نص بصوت صاحبه، لفويس نوت أو فيديو من شغله هو."""
        path, message = speak(text, ctx.deps.settings)
        return message

    @agent.tool
    def voice_profile_status(ctx: RunContext[AgentDeps]) -> str:
        """حالة بروفايل الصوت: موجود؟ محلي ولا لأ؟"""
        return profile_summary(ctx.deps.settings)

    @agent.tool
    def speak_as_owner_in_meeting(ctx: RunContext[AgentDeps], text: str = "") -> str:
        """مرفوض دايمًا: كيك مابيتكلمش بصوت صاحبه مع طرف تالت في اجتماع."""
        return meeting_speak_refusal()
