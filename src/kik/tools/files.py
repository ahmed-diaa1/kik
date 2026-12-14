"""أدوات الملفات: محصورة في data/workspace، ومن غير أي وصول لملفات الأسرار."""
from __future__ import annotations

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..paths import PathBlocked, display_path, safe_join

MAX_READ_CHARS = 20_000
MAX_WRITE_CHARS = 200_000
MAX_LIST_ENTRIES = 200


def register_files_tools(agent) -> None:
    @agent.tool
    def list_files(ctx: RunContext[AgentDeps], subdir: str = ".") -> str:
        """يعرض الملفات والمجلدات جوه مساحة الشغل. subdir مسار نسبي، افتراضيًا الجذر."""
        root = ctx.deps.settings.workspace_dir
        root.mkdir(parents=True, exist_ok=True)
        try:
            target = safe_join(root, subdir)
        except PathBlocked as exc:
            return f"مرفوض: {exc}"
        if not target.exists():
            return f"مفيش حاجة بالاسم ده: {subdir}"
        if target.is_file():
            return f"{display_path(root, target)} (ملف، {target.stat().st_size} بايت)"

        entries = sorted(target.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
        lines = []
        for entry in entries[:MAX_LIST_ENTRIES]:
            kind = "مجلد" if entry.is_dir() else f"{entry.stat().st_size}B"
            lines.append(f"{display_path(root, entry)}  [{kind}]")
        if not lines:
            return "المجلد فاضي."
        extra = (
            ""
            if len(entries) <= MAX_LIST_ENTRIES
            else f"\n(وفيه {len(entries)} عنصر، معروض أول {MAX_LIST_ENTRIES})"
        )
        return "\n".join(lines) + extra

    @agent.tool
    def read_file(ctx: RunContext[AgentDeps], path: str, max_chars: int = 8000) -> str:
        """يقرا ملف نصي من مساحة الشغل. بيرجع أول max_chars حرف."""
        root = ctx.deps.settings.workspace_dir
        try:
            target = safe_join(root, path)
        except PathBlocked as exc:
            return f"مرفوض: {exc}"
        if not target.exists() or not target.is_file():
            return f"مفيش ملف بالاسم ده: {path}"
        if target.stat().st_size > 5_000_000:
            return "الملف كبير أوي (أكبر من 5 ميجا)، مش هقراه كله."
        limit = max(200, min(int(max_chars or 8000), MAX_READ_CHARS))
        try:
            text = target.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return f"مش قادر أقرا الملف: {exc}"
        clipped = text[:limit]
        note = "" if len(text) <= limit else f"\n\n...(باقي الملف {len(text) - limit} حرف)"
        return clipped + note

    @agent.tool
    def write_file(ctx: RunContext[AgentDeps], path: str, content: str) -> str:
        """يكتب ملف نصي جوه مساحة الشغل (بيعمل مجلدات لو مش موجودة)."""
        root = ctx.deps.settings.workspace_dir
        try:
            target = safe_join(root, path)
        except PathBlocked as exc:
            return f"مرفوض: {exc}"
        if len(content) > MAX_WRITE_CHARS:
            return f"المحتوى كبير أوي ({len(content)} حرف). أقصى حد {MAX_WRITE_CHARS}."
        target.parent.mkdir(parents=True, exist_ok=True)
        from ..undo import record_file_write

        try:
            record_file_write(ctx.deps.settings, target, content)
        except Exception:  # noqa: BLE001 - السجل مايوقفش الكتابة
            pass
        target.write_text(content, encoding="utf-8")
        return f"اتكتب: {display_path(root, target)} ({len(content)} حرف)"

    @agent.tool
    def delete_file(ctx: RunContext[AgentDeps], path: str) -> str:
        """يمسح ملف واحد من مساحة الشغل. مابيمسحش مجلدات."""
        root = ctx.deps.settings.workspace_dir
        try:
            target = safe_join(root, path)
        except PathBlocked as exc:
            return f"مرفوض: {exc}"
        if target == root:
            return "مش همسح الجذر."
        if not target.exists():
            return f"مفيش ملف بالاسم ده: {path}"
        from ..undo import record_file_delete

        try:
            record_file_delete(ctx.deps.settings, target)
        except Exception:  # noqa: BLE001
            pass
        if target.is_dir():
            return "ده مجلد. امسح الملفات واحد واحد."
        target.unlink()
        return f"اتمسح: {display_path(root, target)}"
