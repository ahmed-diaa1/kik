"""أدوات الدعم الفني: نظامه إيه، وتأكيد إن الرد فيه تحذير ومصدر."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..tech_support import (
    SYSTEMS,
    known_platforms,
    laptop_platform,
    load_platform,
    platform_needed,
    record_platform,
    review,
)


def register_tech_tools(agent) -> None:
    @agent.tool
    def my_platform(ctx: RunContext[AgentDeps]) -> str:
        """نظام الجهاز اللي أنا شغال عليه + أي نظام صاحبك قاله قبل كده."""
        return known_platforms(ctx.deps.settings)

    @agent.tool
    def set_my_platform(
        ctx: RunContext[AgentDeps],
        system: str,
        version: str = "",
        device: str = "",
    ) -> str:
        """يسجّل نظام صاحبك وإصداره (مثال: windows / 11، أو kali / 2024.4)."""
        settings = ctx.deps.settings
        try:
            platform = record_platform(settings, system, version, device)
        except ValueError:
            return (
                "النظام مش معروف. المتوقع واحد من: "
                + "، ".join(f"{key} ({name})" for key, name in SYSTEMS.items())
            )
        return f"اتسجّل: {platform.label}. هظبط الخطوات على كده."

    @agent.tool
    def check_tech_answer(ctx: RunContext[AgentDeps], answer: str) -> str:
        """يفحص رد دعم فني قبل ما يتبعت: أوامر خطيرة، تحذير، نظام، ومصدر رسمي."""
        settings = ctx.deps.settings
        result = review(answer, settings)
        issues: list[str] = []
        if result["risky"] and not result["warned"]:
            for command, risk in result["risky"]:
                issues.append(f"أمر خطير من غير تحذير: {command} — {risk}")
        if result["needs_platform"]:
            issues.append("الرد فيه أوامر خاصة بنظام، ومش عارف نظام صاحبك — اسأله الأول.")
        if result["has_commands"] and not result["sources"]:
            issues.append(
                "الرد فيه أوامر ومفيهوش مصدر. اذكر المصدر الرسمي (دعم مايكروسوفت/كالي/"
                "أوبونتو/آبل/جوجل أو صفحة البرنامج)، ولو مفيش نت قول إنه من معرفتك."
            )
        elif result["has_commands"] and not result["official"]:
            issues.append("المصدر مش رسمي. الأفضل مصدر رسمي، وقول إن ده اللي لقيته.")
        if not issues:
            return "الرد تمام: فيه تحذيراته، ونظامه معروف، ومصدره مذكور."
        return "لازم تصلّح قبل ما تبعت:\n- " + "\n- ".join(issues)

    @agent.tool
    def platform_question_needed(ctx: RunContext[AgentDeps], question: str) -> str:
        """يقول لو السؤال ده لازم نسأل فيه عن نظامه وإصداره الأول."""
        needed, message = platform_needed(question, ctx.deps.settings)
        if not needed:
            recorded = load_platform(ctx.deps.settings)
            laptop = laptop_platform()
            known = recorded.label if recorded.known else laptop.label
            return f"مش محتاج تسأل. اللي عارفه: {known}"
        return message
