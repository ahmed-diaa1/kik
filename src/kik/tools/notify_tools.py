"""أداة إرسال رسالة لصاحبه على تليجرام — عشان كيك يبدأ الكلام لوحده."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..notify import send_telegram


def register_notify_tools(agent) -> None:
    @agent.tool
    def notify_owner(ctx: RunContext[AgentDeps], text: str) -> str:
        """بيبعت رسالة لصاحبه على تليجرام دلوقتي. استخدمها لو طلب إنك تكلمه، أو لو لازم تنبهه."""
        ok, message = send_telegram(ctx.deps.settings, text)
        return message if ok else f"مش اتبعتت: {message}"
