"""أدوات قراءة المصادر: كيك بياخد لينكات أو ملفات، يقراها، ويحفظ اللي فهمه."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..sources import ingest, list_pending_notes


def register_source_tools(agent) -> None:
    @agent.tool
    def read_sources(ctx: RunContext[AgentDeps], sources: list[str]) -> str:
        """بتقرا قايمة لينكات أو ملفات وتطلع منها معرفة تتحفظ.

        كل مصدر بيتقرا لوحده؛ اللي يفشل بيتقال سببه ومابيوقفش الباقي. الفيديو
        مش بيتقرا. اللي بيتحفظ بيفضل مستني موافقة صاحبه في `learn approve`.
        """
        if not sources:
            return "مفيش مصادر في الطلب."
        try:
            report = ingest(ctx.deps.settings, list(sources), deps=ctx.deps)
        except Exception as exc:  # noqa: BLE001
            return f"مش عارف أقرا المصادر دلوقتي: {type(exc).__name__}: {exc}"
        return report.message()

    @agent.tool
    def pending_source_notes(ctx: RunContext[AgentDeps]) -> str:
        """الملاحظات اللي اتقرت من مصادرها ومستنية موافقة صاحبه."""
        rows = list_pending_notes(ctx.deps.settings)
        if not rows:
            return "مفيش ملاحظات مصادر مستنية."
        return "\n".join(f"- {path.stem}" for path in rows)
