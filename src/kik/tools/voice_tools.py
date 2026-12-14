"""أدوات صوت صاحبك: قراءة رسايله الأخيرة، وتسجيل ملاحظة على أسلوبه."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..owner_voice import recent_user_messages as _recent_messages


def register_voice_tools(agent) -> None:
    @agent.tool
    def recent_user_messages(ctx: RunContext[AgentDeps], limit: int = 15) -> str:
        """آخر رسايل صاحبك في الشات ده (من التاريخ المحفوظ على الجهاز)."""
        count = max(1, min(int(limit or 15), 40))
        rows = _recent_messages(ctx.deps.db, ctx.deps.chat_id, limit=count)
        if not rows:
            return "مفيش رسايل محفوظة لسه في الشات ده."
        return "\n".join(f"- {row[:300]}" for row in rows)

    @agent.tool
    def learn_style(ctx: RunContext[AgentDeps], note: str) -> str:
        """يسجل ملاحظة على أسلوب صاحبك في الكلام، عشان أرد عليه صح بعدين.

        اكتب وصف للأسلوب (كلمة بيستخدمها، طريقة سؤاله، نبرته)، مش نسخة من رسالته.
        """
        voice = ctx.deps.owner_voice
        if voice is None:
            return "ملف الصوت مش متاح في الوضع الحالي."
        try:
            path = voice.append_note(note)
        except Exception as exc:  # noqa: BLE001
            return f"مش قادر أسجل الملاحظة: {exc}"
        return f"اتسجلت في ملاحظاتي على أسلوبه: {path.name}"
