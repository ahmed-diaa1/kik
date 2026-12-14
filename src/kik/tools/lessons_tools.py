"""أداة كتابة درس جديد في ملف الدروس، بالشكل الثابت."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from pydantic_ai import RunContext

from ..deps import AgentDeps


def _next_index(body: str) -> int:
    numbers = [int(match) for match in re.findall(r"^## (\d+)\.", body, re.MULTILINE)]
    return (max(numbers) + 1) if numbers else 1


def append_lesson(settings, situation: str, lesson: str, apply_how: str) -> tuple[bool, str]:
    from ..personalise import append_lesson as add_personal_lesson

    return add_personal_lesson(settings, situation, lesson, apply_how)


def register_lessons_tools(agent) -> None:
    @agent.tool
    def add_lesson(
        ctx: RunContext[AgentDeps], situation: str, lesson: str, apply_how: str
    ) -> str:
        """يكتب درس اتعلمه من شغل حقيقي في ملف الدروس.

        situation: اللي حصل بالظبط. lesson: اللي اتعلمته. apply_how: هتعمله
        إيه المرة الجاية. الدروس بتتحمّل مع شخصيتك، فمابترجعش تتنسي.
        """
        ok, message = append_lesson(ctx.deps.settings, situation, lesson, apply_how)
        return message
