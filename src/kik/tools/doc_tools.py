"""أدوات الملفات: فهرسة وسؤال، محلي بالكامل."""
from __future__ import annotations

from pathlib import Path

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..doc_index import DocError, format_citations, open_index


def _resolve(settings, raw: str) -> Path:
    """مسار الملف: مطلق زي ما هو، ونسبي بيتدور في مساحة الشغل والمجلدات المعروفة."""
    path = Path(raw or "").expanduser()
    if path.is_absolute():
        return path
    for base in (settings.workspace_dir, settings.docs_dir, settings.data_dir, settings.repo_root):
        candidate = Path(base) / path
        if candidate.exists():
            return candidate
    return Path(settings.workspace_dir) / path


def register_doc_tools(agent) -> None:
    @agent.tool
    def index_document(ctx: RunContext[AgentDeps], path: str) -> str:
        """يفهرس ملف PDF أو DOCX أو نص على الجهاز، عشان تقدر تسأل عليه من غير نت."""
        settings = ctx.deps.settings
        target = _resolve(settings, path)
        try:
            index = open_index(settings)
            doc_id, chunks, message = index.add(target)
        except DocError as exc:
            return f"مش هينفع أفهرس الملف: {exc}"
        except Exception as exc:  # noqa: BLE001
            return f"الفهرسة فشلت: {type(exc).__name__}: {exc}"
        return (
            f"{message}\nالملف: {target.name} (المعرّف: {doc_id})\n"
            "اسأل عليه بـ ask_document، والإجابة هتجيلك بالصفحة أو القسم."
        )

    @agent.tool
    def ask_document(ctx: RunContext[AgentDeps], question: str, document: str = "") -> str:
        """يسأل في الملفات المفهرسة وبيرجع مقاطع مع الصفحة/القسم. لو مفيش حاجة، بيقول إنها مش في الملف."""
        settings = ctx.deps.settings
        clean = (question or "").strip()
        if not clean:
            return "اكتب السؤال."
        try:
            index = open_index(settings)
            citations = index.search(clean, doc=document, limit=5)
        except Exception as exc:  # noqa: BLE001
            return f"البحث في الملفات فشل: {type(exc).__name__}: {exc}"
        return format_citations(citations, clean)

    @agent.tool
    def list_documents(ctx: RunContext[AgentDeps]) -> str:
        """قايمة الملفات المفهرسة على الجهاز."""
        settings = ctx.deps.settings
        try:
            rows = open_index(settings).docs()
        except Exception as exc:  # noqa: BLE001
            return f"مش قادر أقرا الفهرس: {type(exc).__name__}: {exc}"
        if not rows:
            return "مفيش ملفات مفهرسة لسه. ابعتلي ملف PDF أو DOCX أو نص وأنا أفهرسه."
        lines = ["الملفات المفهرسة:"]
        for row in rows:
            pages = f"، {row.pages} صفحة" if row.pages else ""
            lines.append(f"- {row.name} ({row.chunks} جزء{pages}) — {row.id}")
        return "\n".join(lines)
