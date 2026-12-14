"""أدوات الترجمة الفورية: جملة بجملة، مصطلحات مثبتة، وترانسكريبت."""
from __future__ import annotations

from pathlib import Path

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..interpreter import Interpreter, add_term, load_terms


def _session(ctx: RunContext[AgentDeps]) -> Interpreter:
    interpreter = getattr(ctx.deps, "interpreter", None)
    if interpreter is None:
        interpreter = Interpreter(ctx.deps.settings)
        try:
            ctx.deps.interpreter = interpreter
        except Exception:  # noqa: BLE001
            pass
    return interpreter


def register_interpreter_tools(agent) -> None:
    @agent.tool
    def interpreter_turn(ctx: RunContext[AgentDeps], text: str, speaker: str = "owner") -> str:
        """يترجم جملة في المحادثة: كلامه → إنجليزي، كلام الطرف التاني → عربي.

        اللغة بتتكشف لكل جملة لوحدها، والمصطلحات التقنية بتفضل لاتيني.
        """
        entry = _session(ctx).handle(text, speaker)
        if not entry.ok:
            return f"مش قادر أترجم: {entry.note}"
        return entry.line()

    @agent.tool
    def interpreter_pin_term(ctx: RunContext[AgentDeps], term: str) -> str:
        """يثبت مصطلح مابيتترجمش أبدًا (يفضل زي ما هو)."""
        ok, message = add_term(ctx.deps.settings, term)
        return message

    @agent.tool
    def interpreter_transcript(ctx: RunContext[AgentDeps]) -> str:
        """الترانسكريبت اللي اتقال في الجلسة دي بالوقت والاتجاه."""
        interpreter = _session(ctx)
        text = interpreter.transcript()
        terms = load_terms(ctx.deps.settings)
        if terms:
            text += "\n\nمصطلحات مثبتة: " + ", ".join(terms)
        return text

    @agent.tool
    def interpreter_from_meeting(ctx: RunContext[AgentDeps], meeting_id: str = "") -> str:
        """يترجم ترانسكريبت اجتماع محفوظ، سطر بسطر، ويحفظ الجلسة."""
        from ..meetings import MeetingStore

        store = MeetingStore(Path(ctx.deps.settings.data_dir) / "meetings")
        record = store.load(meeting_id) if meeting_id else store.last_open()
        if record is None or not record.transcript_path:
            return "مفيش ترانسكريبت محفوظ للاجتماع ده."
        path = Path(record.transcript_path)
        if not path.exists():
            return "ملف الترانسكريبت مش موجود."
        interpreter = Interpreter(ctx.deps.settings)
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            speaker = "other" if "متكلم" in line else "owner"
            interpreter.handle(line, speaker=speaker)
        saved = interpreter.save()
        return interpreter.transcript(limit=30) + f"\n\n(اتحفظ في {saved})"
