"""أدوات النشر المجدول: جدول، موافقة أول هدف، لوج."""
from __future__ import annotations

from pathlib import Path

from pydantic_ai import RunContext

from ..approvals import request_action
from ..deps import AgentDeps
from ..publisher import Publisher


def register_publish_tools(agent) -> None:
    @agent.tool
    def publish_add(
        ctx: RunContext[AgentDeps],
        target: str,
        files: list[str],
        when: str,
        course: str = "",
        folder: str = "",
    ) -> str:
        """يجدول نشر ملفات على هدف في وقت محدد (ISO: 2026-12-20T09:00).

        أول مرة على هدف جديد بتحتاج /confirm.
        """
        publisher = Publisher(ctx.deps.settings)
        resolved = []
        for name in files:
            path = Path(name)
            if not path.is_absolute():
                path = Path(ctx.deps.settings.workspace_dir) / name
            resolved.append(str(path))
        ok, message = publisher.add(target, resolved, when, course)
        if not ok:
            return message
        waiting = [
            row
            for row in publisher.store.load()
            if row.target == target and row.status == "waiting_approval"
        ]
        if waiting:
            item = waiting[-1]
            pending_id = request_action(
                ctx.deps.db,
                "publish_target",
                ctx.deps.chat_id,
                f"أول نشر على \"{target}\": {', '.join(Path(n).name for n in resolved)}",
                {"item_id": item.id, "folder": folder},
            )
            return (
                f"{message}\nلو موافق على الهدف ده، اكتب: /confirm {pending_id}\n"
                "(ده بيفتح الهدف للنشر الجاي كمان، مش مرة واحدة)"
            )
        return message

    @agent.tool
    def publish_week(ctx: RunContext[AgentDeps], rows: list[dict]) -> str:
        """يجدول أسبوع كامل مرة واحدة.

        كل صف: {"target": "...", "files": ["..."], "when": "2026-12-20T09:00", "course": "..."}
        """
        publisher = Publisher(ctx.deps.settings)
        prepared = []
        for row in rows or []:
            item = dict(row)
            files = []
            for name in item.get("files") or []:
                path = Path(str(name))
                if not path.is_absolute():
                    path = Path(ctx.deps.settings.workspace_dir) / str(name)
                files.append(str(path))
            item["files"] = files
            prepared.append(item)
        ok, message = publisher.add_week(prepared)
        return message

    @agent.tool
    def publish_queue(ctx: RunContext[AgentDeps]) -> str:
        """اللي في طابور النشر + اللي مستني موافقة + آخر اللوج."""
        publisher = Publisher(ctx.deps.settings)
        lines = [publisher.format_queue()]
        log = publisher.store.recent_log(5)
        if log:
            lines.append("")
            lines.append("آخر اللي حصل:")
            lines += [
                f"- {row['ts']} | {row['action']} | {row['id']} | {row.get('detail', '')[:80]}"
                for row in log
            ]
        return "\n".join(lines)

    @agent.tool
    def publish_cancel(ctx: RunContext[AgentDeps], item_id: str) -> str:
        """يلغي نشر مجدول."""
        ok, message = Publisher(ctx.deps.settings).cancel(item_id)
        return message

    @agent.tool
    def publish_edit(ctx: RunContext[AgentDeps], item_id: str, when: str = "", course: str = "") -> str:
        """يعدل وقت أو كورس لعنصر مجدول."""
        ok, message = Publisher(ctx.deps.settings).edit(item_id, when, course)
        return message
