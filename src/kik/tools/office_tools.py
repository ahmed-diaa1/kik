"""أدوات المستندات: PDF (Chromium) و Word (python-docx) عربي RTL."""
from __future__ import annotations

from pathlib import Path

from pydantic_ai import RunContext

from ..deps import AgentDeps


def register_office_tools(agent) -> None:
    @agent.tool
    def make_pdf(
        ctx: RunContext[AgentDeps],
        text: str,
        title: str = "",
        filename: str = "",
        rtl: bool = True,
    ) -> str:
        """بيحوّل نص/ماركداون بسيط لملف PDF عربي مظبوط (Chromium محلي، من غير نت)."""
        from ..pdf_engine import text_to_pdf

        settings = ctx.deps.settings
        name = (filename or "document").strip()
        if not name.lower().endswith(".pdf"):
            name += ".pdf"
        target = Path(settings.workspace_dir) / "documents" / name
        path, note = text_to_pdf(text, target, title=title, settings=settings, direction="rtl" if rtl else "ltr")
        if path is None:
            return f"مش هينفع أعمل PDF: {note}"
        return f"{note}\nالمسار: {path}"

    @agent.tool
    def make_docx(
        ctx: RunContext[AgentDeps],
        text: str,
        title: str = "",
        filename: str = "",
        rtl: bool = True,
    ) -> str:
        """بيحوّل نص/ماركداون بسيط لملف Word (docx) عربي RTL."""
        from ..docx_engine import write_docx

        settings = ctx.deps.settings
        name = (filename or "document").strip()
        if not name.lower().endswith(".docx"):
            name += ".docx"
        target = Path(settings.workspace_dir) / "documents" / name
        path, note = write_docx(text, target, title=title, settings=settings, rtl=rtl)
        if path is None:
            return f"مش هينفع أعمل ملف Word: {note}"
        return f"{note}\nالمسار: {target}"

    @agent.tool
    def make_pptx(
        ctx: RunContext[AgentDeps],
        text: str,
        title: str = "",
        filename: str = "",
        rtl: bool = True,
    ) -> str:
        """يعمل عرض PowerPoint عربي: `#` عنوان شريحة، `-` نقطة."""
        from ..slides_sheets import write_pptx

        settings = ctx.deps.settings
        name = (filename or "presentation").strip()
        if not name.lower().endswith(".pptx"):
            name += ".pptx"
        target = Path(settings.workspace_dir) / "documents" / name
        path, note = write_pptx(text, target, title=title, settings=settings, rtl=rtl)
        if path is None:
            return f"مش هينفع أعمل عرض: {note}"
        return f"{note}\nالمسار: {target}"

    @agent.tool
    def make_xlsx(
        ctx: RunContext[AgentDeps],
        table: str,
        sheet_title: str = "Sheet1",
        filename: str = "",
        rtl: bool = True,
    ) -> str:
        """يعمل ملف Excel من جدول CSV/TSV (أو سطور بـ|). الأرقام بتفضل أرقام."""
        from ..slides_sheets import write_xlsx

        settings = ctx.deps.settings
        name = (filename or "table").strip()
        if not name.lower().endswith(".xlsx"):
            name += ".xlsx"
        target = Path(settings.workspace_dir) / "documents" / name
        path, note = write_xlsx(table, target, sheet_title=sheet_title, settings=settings, rtl=rtl)
        if path is None:
            return f"مش هينفع أعمل جدول: {note}"
        return f"{note}\nالمسار: {target}"

    @agent.tool
    def office_status(ctx: RunContext[AgentDeps]) -> str:
        """حالة محركات المستندات على الجهاز (PDF و Word)."""
        from ..docx_engine import status as docx_status
        from ..pdf_engine import status as pdf_status

        from ..slides_sheets import status as deck_status

        pdf = pdf_status()
        word = docx_status()
        decks = deck_status()
        return "\n".join(
            [
                f"PDF: {'جاهز' if pdf['available'] else pdf['note']}",
                f"Word: {'جاهز' if word['available'] else word['note']}",
                f"PowerPoint: {'جاهز' if decks['pptx'] else decks['pptx_note']}",
                f"Excel: {'جاهز' if decks['xlsx'] else decks['xlsx_note']}",
            ]
        )
