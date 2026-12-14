"""أداة الهوية: كيك يحمّل DESIGN.md قبل أي حاجة شكلها بصري."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..design import format_design, load_design as load_design_doc


def register_design_tools(agent) -> None:
    @agent.tool
    def load_design(ctx: RunContext[AgentDeps]) -> str:
        """بيحمّل DESIGN.md: الألوان والخطوط والهوامش وقواعد الصوت.

        استخدمها قبل أي مخرج شكله بصري: برومبت صورة، كارت بوست، PDF،
        سلايد، صفحة، أو تنسيق مستند. متخترعش قيم من دماغك.
        """
        design = load_design_doc(ctx.deps.settings)
        if design is None:
            return (
                "مفيش DESIGN.md. حط ملف في design/DESIGN.md أو "
                "data/personal/design/DESIGN.md، وبعدها هعرف أستخدمه."
            )
        return format_design(design)
