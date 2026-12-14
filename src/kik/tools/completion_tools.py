"""أدوات معايير الإنجاز: كيك بيفحص شغله على شروط المهارة قبل ما يسلّم."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..completion import Check, CompletionLog, completions_path, now_stamp, parse_evidence, render
from ..deps import AgentDeps
from ..skills import get_skill, load_skills


def register_completion_tools(agent) -> None:
    @agent.tool
    def check_completion(ctx: RunContext[AgentDeps], skill: str, evidence: str) -> str:
        """بيفحص معايير إنجاز مهارة قبل ما تكتب تقريرك.

        evidence: سطر لكل معيار، بالشكل "1: اللي عملته عشان أتأكد" لو اتحقق،
        و"2!: اللي فشل وليه" لو مش متحقق. لازم كل المعايير يكون لها سطر،
        ولو معيار ناقص مش هيتسجل الفحص.
        """
        found = get_skill(ctx.deps.settings, skill)
        if found is None:
            available = ", ".join(item.name for item in load_skills(ctx.deps.settings)) or "(مفيش)"
            return f"مفيش مهارة اسمها {skill}. المتاح: {available}"

        if not found.criteria:
            return (
                f"مهارة {found.name} ملهاش قسم معايير إنجاز، فمفيش حاجة أفحصها. "
                "راجع شغلك بنفسك، وقول في تقريرك أي حاجة ناقصة بصراحة."
            )

        entries, missing, unknown = parse_evidence(list(found.criteria), evidence)
        if unknown:
            numbers = "، ".join(str(number) for number in unknown)
            return (
                f"أرقام مش في معايير {found.name}: {numbers}. "
                f"المعايير مرقّمة من 1 لـ {len(found.criteria)}."
            )
        if missing:
            lines = "\n".join(
                f"{number}. {found.criteria[number - 1]}" for number in missing
            )
            return (
                "مش هسجل الفحص: فيه معايير من غير إجابة. سطر لكل واحد:\n"
                f"{lines}\n\n"
                'الشكل: "1: اللي عملته" لو اتحقق، أو "2!: اللي فشل وليه" لو لأ.'
            )

        check = Check(
            skill=found.name,
            entries=entries,
            chat_id=ctx.deps.chat_id,
            ts=now_stamp(),
        )
        trace = getattr(ctx.deps, "trace", None)
        if trace is not None:
            trace.skill_loaded(found.name)
            trace.add(check)
        CompletionLog(completions_path(ctx.deps.settings)).record(check)
        return render(check)

    @agent.tool
    def completion_history(ctx: RunContext[AgentDeps], limit: int = 5) -> str:
        """آخر فحوص معايير الإنجاز اللي عملتها، عشان تعرف إنت فين."""
        log = CompletionLog(completions_path(ctx.deps.settings))
        rows = log.recent(limit=max(1, min(int(limit or 5), 20)))
        if not rows:
            return "مفيش فحوص معايير إنجاز مسجلة."
        lines = []
        for row in rows:
            mark = "تمام" if row.get("ok") else f"{row.get('failed', 0)} مش متحقق"
            lines.append(f"- {row.get('ts', '')} | {row.get('skill', '')} | {mark}")
        stats = log.stats()
        lines.append(f"\nالمجموع: {stats['total']} فحص، منها {stats['failed']} فيه معيار مش متحقق")
        return "\n".join(lines)
