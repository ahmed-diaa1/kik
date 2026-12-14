"""أداة التعلّم: كيك يبحث ويكتب مهارة لنفسه، وبتفضل مستنية موافقة صاحبه."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..learn import learn_topic, list_pending


def register_learn_tools(agent) -> None:
    @agent.tool
    def learn_new_skill(ctx: RunContext[AgentDeps], topic: str) -> str:
        """بتعلم حاجة جديدة: يبحث عن الموضوع ويكتبه مهارة. المهارة مش بتشتغل غير بموافقة صاحبه."""
        try:
            learned = learn_topic(ctx.deps.settings, topic, deps=ctx.deps)
        except Exception as exc:  # noqa: BLE001
            return f"مش عارف أتعلم دلوقتي: {type(exc).__name__}: {exc}"
        return learned.message()

    @agent.tool
    def pending_skills(ctx: RunContext[AgentDeps]) -> str:
        """المهارات اللي اتعلمتها ومستنية موافقة صاحبه."""
        rows = list_pending(ctx.deps.settings)
        if not rows:
            return "مفيش مهارات مستنية."
        return "\n".join(f"- {path.stem}" for path in rows)
