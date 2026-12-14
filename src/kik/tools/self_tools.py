"""أدوات كيك عن نفسه: ملفه، وعوده، ومراجعته الأسبوعية.

دي مش أدوات بتغيّر حاجة عند حد تاني، دي كيك بيمسك نفسه.
"""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..promises import PromiseError
from ..self_model import SECTIONS


def register_self_tools(agent) -> None:
    # ---------------- ملفه عن نفسه ----------------
    @agent.tool
    def self_note(ctx: RunContext[AgentDeps], section: str, text: str) -> str:
        """يكتب سطر في ملفه عن نفسه.

        section واحد من: strengths (فين أنا كويس)، lessons (اتعلمت ايه)،
        failures (فين فشلت)، decisions (قرارات وليه).
        """
        if ctx.deps.self_model is None:
            return "ملف النفس مش متاح في الوضع الحالي."
        try:
            path = ctx.deps.self_model.append(section, text)
        except Exception as exc:  # noqa: BLE001
            return f"مش قادر أكتب في ملفي: {exc}. الأقسام: {', '.join(SECTIONS)}"
        return f"اتكتب في ملفي ({section}): {path.name}"

    @agent.tool
    def read_self_model(ctx: RunContext[AgentDeps]) -> str:
        """يقرا ملف كيك عن نفسه كامل."""
        if ctx.deps.self_model is None:
            return "ملف النفس مش متاح في الوضع الحالي."
        return ctx.deps.self_model.read()

    # ---------------- الوعود ----------------
    @agent.tool
    def promise(ctx: RunContext[AgentDeps], text: str, due: str, why: str = "") -> str:
        """يسجل وعد. due: '+2h' أو '+3d' أو '2026-12-14T18:00'.

        أي حاجة بتقول إنك هتعملها لازم تتسجل هنا، عشان تفضل مسؤول عنها.
        """
        if ctx.deps.promises is None:
            return "سجل الوعود مش متاح في الوضع الحالي."
        try:
            item = ctx.deps.promises.add(text, due, ctx.deps.chat_id, why)
        except PromiseError as exc:
            return f"مش هينفع: {exc}"
        return (
            f"اتسجل وعد {item['id']}: {item['text'][:90]} | مستحق {item['due_at']}. "
            "هفضل فاكره وهلاحقه."
        )

    @agent.tool
    def promises_list(ctx: RunContext[AgentDeps], status: str = "open") -> str:
        """يعرض الوعود. status: open أو done أو dropped أو all."""
        if ctx.deps.promises is None:
            return "سجل الوعود مش متاح في الوضع الحالي."
        return ctx.deps.promises.format(status=status)

    @agent.tool
    def promise_done(ctx: RunContext[AgentDeps], promise_id: str, note: str = "") -> str:
        """يقفل وعد إنه اتنفذ."""
        if ctx.deps.promises is None:
            return "سجل الوعود مش متاح في الوضع الحالي."
        ok, message = ctx.deps.promises.done(promise_id, note)
        return message

    @agent.tool
    def promise_drop(ctx: RunContext[AgentDeps], promise_id: str, reason: str) -> str:
        """يلغي وعد. السبب إجباري، وبيتكتب في ملف كيك عن نفسه."""
        if ctx.deps.promises is None:
            return "سجل الوعود مش متاح في الوضع الحالي."
        ok, message = ctx.deps.promises.drop(promise_id, reason, ctx.deps.self_model)
        return message

    # ---------------- المراجعة الأسبوعية ----------------
    @agent.tool
    def my_stats(ctx: RunContext[AgentDeps]) -> str:
        """أرقام كيك عن نفسه: ردود، موديلات، وعود، ذاكرة، مراجعات."""
        deps = ctx.deps
        promises = deps.promises.stats() if deps.promises else {}
        turns = deps.db.recent_turns(limit=200)
        failed = sum(1 for row in turns if not row.get("ok"))
        self_stats = deps.self_model.stats() if deps.self_model else {}
        memory = deps.memory.stats()
        return (
            f"ردود متسجلة: {len(turns)} (فشل {failed})\n"
            f"وعود: مفتوحة {promises.get('open', 0)} | اتنفذت {promises.get('done', 0)} | "
            f"اتلغت {promises.get('dropped', 0)}\n"
            f"ملاحظات الذاكرة: {memory.get('notes', 0)}\n"
            f"ملفي عن نفسي: {self_stats.get('entries', 0)} سطر، "
            f"مراجعات: {self_stats.get('reviews', 0)}"
        )

    @agent.tool
    def save_weekly_review(
        ctx: RunContext[AgentDeps],
        what_worked: str,
        what_didnt: str,
        one_change: str,
    ) -> str:
        """يكتب مراجعة الأسبوع: اللي اشتغل، اللي ماشتغلش، وتغيير واحد.

        التغيير الواحد بيتحول لفكرة في مقترحات تطوير الذات، ومش بيتطبق
        غير لما يعدي البوابة وموافقة صاحبك.
        """
        if ctx.deps.self_model is None:
            return "ملف النفس مش متاح في الوضع الحالي."
        if not (one_change or "").strip():
            return "المراجعة لازم يكون فيها تغيير واحد على الأقل."

        stats = ""
        try:
            if ctx.deps.promises is not None:
                numbers = ctx.deps.promises.stats()
                stats = (
                    f"- وعود مفتوحة: {numbers.get('open', 0)}\n"
                    f"- وعود اتنفذت: {numbers.get('done', 0)}\n"
                    f"- وعود اتلغت: {numbers.get('dropped', 0)}"
                )
        except Exception:  # noqa: BLE001
            stats = ""

        path = ctx.deps.self_model.save_review(
            what_worked, what_didnt, one_change, stats=stats
        )

        from ..db import new_id

        idea_id = new_id("idea")
        ctx.deps.db.add_proposal(
            idea_id,
            f"من مراجعة {path.stem}: {one_change.strip()[:200]}",
            [],
            status="idea",
        )
        return (
            f"المراجعة اتحفظت: {path.name}. "
            f"وفكرة التغيير اتسجلت {idea_id} في المقترحات (مش هتتطبق لوحدها)."
        )
