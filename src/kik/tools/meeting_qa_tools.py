"""أداة سؤال وجواب على الاجتماعات: بالمعنى، مع اقتباس الاجتماع والوقت."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..meeting_qa import MeetingQA


def register_meeting_qa_tools(agent) -> None:
    @agent.tool
    def ask_meetings(ctx: RunContext[AgentDeps], question: str, meeting_id: str = "") -> str:
        """يسأل عن اللي اتقال في اجتماع أو أكتر، ويجاوب بالاجتماع والوقت.

        البحث بالمعنى مش بالكلمة الحرفية (ميزانية بتلاقي "المصروفات" و"المبلغ").
        لو مفيش ذكر، بيقول مفيش ذكر بدل ما يخترع.
        """
        ok, message = MeetingQA(ctx.deps.settings).ask(question, meeting_id)
        return message
