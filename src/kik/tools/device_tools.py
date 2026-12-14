"""أدوات الأجهزة: إجابة صادقة عن اللي ينفع واللي مش ينفع."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..device_control import can_control, format_capabilities


def register_device_tools(agent) -> None:
    @agent.tool
    def device_capabilities(ctx: RunContext[AgentDeps]) -> str:
        """إيه اللي كيك يقدر يعمله في الأجهزة، وإيه اللي مش ممكن (بصراحة)."""
        return format_capabilities(ctx.deps.settings)

    @agent.tool
    def can_i_control(ctx: RunContext[AgentDeps], device: str) -> str:
        """يرد على سؤال 'تقدر تتحكم في ...؟' بالإجابة الصادقة والحدود."""
        _, message = can_control(device)
        return message
