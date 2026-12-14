"""أدوات تطوير الذات. الوكيل بيقترح ويختبر، والبشر بس هو اللي بيوافق."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..selfdev import create_proposal, run_gate
from ..selfdev.protected import EDITABLE_GLOBS


def register_selfdev_tools(agent) -> None:
    @agent.tool
    def propose_self_edit(
        ctx: RunContext[AgentDeps], reason: str, files: dict[str, str]
    ) -> str:
        """يقترح تعديل على كوده هو (أداة جديدة أو تحسين برومبته).

        files: مسار الملف -> المحتوى الكامل الجديد.
        المسموح بس: src/kik/tools/*.py و prompts/*.md
        التعديل مابيتطبقش لوحده: لازم يعدي الاختبارات وموافقة صاحبك.
        """
        proposal_id, error = create_proposal(ctx.deps.settings, reason, files)
        if error:
            return f"مرفوض: {error}"
        return (
            f"اتسجل اقتراح {proposal_id}. المسموح بيه: {', '.join(EDITABLE_GLOBS)}. "
            "الخطوة اللي بعدها: run_self_edit_gate عشان يتشغل عليه الاختبارات."
        )

    @agent.tool
    def run_self_edit_gate(ctx: RunContext[AgentDeps], proposal_id: str) -> str:
        """يشغّل بوابة الاختبارات على اقتراح تعديل (نسخة مؤقتة + pytest + تجربة كاملة)."""
        result = run_gate(ctx.deps.settings, (proposal_id or "").strip())
        return result.summary()

    @agent.tool
    def list_self_edits(ctx: RunContext[AgentDeps]) -> str:
        """يعرض آخر مقترحات التعديل وحالتها."""
        rows = ctx.deps.db.list_proposals(limit=10)
        if not rows:
            return "مفيش مقترحات تعديل."
        return "\n".join(
            f"- {row['id']} | {row['status']} | {row['reason'][:80]}" for row in rows
        )

    @agent.tool
    def show_self_edit(ctx: RunContext[AgentDeps], proposal_id: str) -> str:
        """يعرض تفاصيل اقتراح تعديل والفرق اللي فيه."""
        proposal = ctx.deps.db.get_proposal((proposal_id or "").strip())
        if not proposal:
            return f"مفيش اقتراح بالرقم ده: {proposal_id}"
        parts = [
            f"الاقتراح: {proposal['id']}",
            f"الحالة: {proposal['status']}",
            f"السبب: {proposal['reason']}",
            f"الملفات: {', '.join(proposal['files'])}",
        ]
        if proposal.get("diff"):
            parts.append("--- الفرق ---\n" + proposal["diff"][:4000])
        if proposal.get("gate_log"):
            parts.append("--- نتيجة البوابة ---\n" + proposal["gate_log"][:2000])
        return "\n".join(parts)
