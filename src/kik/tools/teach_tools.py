"""أدوات التعليم من الصفر: خطة مرتبة وتقدم."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..teach import build_course, complete_step, format_course, format_topics, store


def register_teach_tools(agent) -> None:
    @agent.tool
    def teach_plan(ctx: RunContext[AgentDeps], topic: str, steps_json: str, goal: str = "", level: str = "zero") -> str:
        """يحفظ خطة تعليم من الصفر. steps_json: قايمة JSON فيها title و objective لكل درس، واختياري exercise و check و requires."""
        import json

        try:
            steps = json.loads(steps_json)
        except json.JSONDecodeError as exc:
            return f"الصيغة مش JSON سليم: {exc}"
        if not isinstance(steps, list):
            return "لازم قايمة دروس (JSON array)."
        try:
            course = build_course(topic, steps, goal=goal, level=level)
        except ValueError as exc:
            return f"مش هينفع: {exc}"
        store(ctx.deps.settings).save(course)
        return format_course(course)

    @agent.tool
    def teach_progress(ctx: RunContext[AgentDeps], topic: str) -> str:
        """الخطة وتقدمه فيها."""
        course = store(ctx.deps.settings).get(topic)
        if course is None:
            return f"مفيش خطة باسم {topic}. المتاح:\n" + format_topics(ctx.deps.settings)
        return format_course(course)

    @agent.tool
    def teach_complete(ctx: RunContext[AgentDeps], topic: str, index: int, note: str = "") -> str:
        """يعلّم درس كخلص (بعد ما يجاوب سؤال التحقق)."""
        _, message = complete_step(ctx.deps.settings, topic, index, note)
        return message

    @agent.tool
    def teach_list(ctx: RunContext[AgentDeps]) -> str:
        """خطط التعليم المحفوظة."""
        return format_topics(ctx.deps.settings)
