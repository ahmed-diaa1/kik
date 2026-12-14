"""أدوات جوجل: جيميل، كالندر، درايف.

القراءة مجانية (مابتحتاجش موافقة). أي كتابة (إرسال، درافت، موعد) بتتحول
لإجراء مستني موافقة، ومابتنفذش غير بأمر /confirm من صاحب البوت.
"""
from __future__ import annotations

from pathlib import Path

from pydantic_ai import RunContext

from ..approvals import request_action
from ..deps import AgentDeps
from ..google_api import GoogleApiError
from ..google_auth import GoogleAuthError, status as google_status_text
from ..paths import PathBlocked, display_path, safe_join


def _client(ctx: RunContext[AgentDeps]):
    return ctx.deps.google


def _error_text(exc: Exception) -> str:
    if isinstance(exc, (GoogleAuthError, GoogleApiError)):
        return str(exc)
    return f"جوجل مشتغلش: {type(exc).__name__}: {exc}"


def register_google_tools(agent) -> None:
    # ---------------- حالة الاتصال ----------------
    @agent.tool
    def google_status(ctx: RunContext[AgentDeps]) -> str:
        """يقول إذا كان جوجل متظبط ومتسجل دخول ولا لأ."""
        return google_status_text(ctx.deps.settings)

    # ---------------- جيميل: قراءة ----------------
    @agent.tool
    def gmail_search(ctx: RunContext[AgentDeps], query: str, limit: int = 5) -> str:
        """يدور في الجيميل. query بنفس صيغة جوجل: from:، subject:، after:، أو كلام عادي."""
        client = _client(ctx)
        if client is None:
            return "جوجل مش متاح في الوضع الحالي."
        try:
            messages = client.search_messages(query, limit=limit)
        except Exception as exc:  # noqa: BLE001
            return _error_text(exc)
        if not messages:
            return "مفيش رسايل مطابقة."
        lines = []
        for item in messages:
            lines.append(
                f"- [{item.get('id')}] من: {item.get('from', '')} | {item.get('subject', '')} "
                f"| {item.get('date', '')}\n  {item.get('snippet', '')[:160]}"
            )
        return "\n".join(lines)

    @agent.tool
    def gmail_read(ctx: RunContext[AgentDeps], message_id: str) -> str:
        """يقرا رسالة كاملة بالـ id اللي رجع من gmail_search."""
        client = _client(ctx)
        if client is None:
            return "جوجل مش متاح في الوضع الحالي."
        try:
            message = client.get_message((message_id or "").strip())
        except Exception as exc:  # noqa: BLE001
            return _error_text(exc)
        return (
            f"من: {message.get('from', '')}\n"
            f"إلى: {message.get('to', '')}\n"
            f"الموضوع: {message.get('subject', '')}\n"
            f"التاريخ: {message.get('date', '')}\n\n"
            f"{message.get('body', '')}"
        )

    # ---------------- جيميل: كتابة (محتاجة موافقة) ----------------
    @agent.tool
    def gmail_draft(
        ctx: RunContext[AgentDeps], to: str, subject: str, body: str, cc: str = ""
    ) -> str:
        """يجهّز مسودة إيميل. المسودة مش بتتعمل غير بعد موافقة صاحبك."""
        if not (to or "").strip():
            return "لازم تحدد المستلم."
        summary = f"مسودة إيميل لـ {to} بموضوع: {subject}"
        pending_id = request_action(
            ctx.deps.db,
            "gmail_draft",
            ctx.deps.chat_id,
            summary,
            {"to": to, "subject": subject, "body": body, "cc": cc},
        )
        return (
            f"محتاج موافقة قبل ما أعمل المسودة. الإجراء: {pending_id}\n"
            f"إلى: {to}\nالموضوع: {subject}\nالنص:\n{body}\n\n"
            f"اكتب /confirm {pending_id} للموافقة، أو /cancel {pending_id} للإلغاء."
        )

    @agent.tool
    def gmail_send(
        ctx: RunContext[AgentDeps], to: str, subject: str, body: str, cc: str = ""
    ) -> str:
        """يبعت إيميل. مابيبعتش حاجة غير بعد موافقة صريحة من صاحبك."""
        if not (to or "").strip() or "@" not in to:
            return "المستلم مش مظبوط. اكتب إيميل صحيح."
        summary = f"إرسال إيميل لـ {to} بموضوع: {subject}"
        pending_id = request_action(
            ctx.deps.db,
            "gmail_send",
            ctx.deps.chat_id,
            summary,
            {"to": to, "subject": subject, "body": body, "cc": cc},
        )
        return (
            f"محتاج موافقة قبل الإرسال. الإجراء: {pending_id}\n"
            f"إلى: {to}\nالموضوع: {subject}\nالنص:\n{body}\n\n"
            f"اكتب /confirm {pending_id} للموافقة، أو /cancel {pending_id} للإلغاء."
        )

    # ---------------- كالندر ----------------
    @agent.tool
    def calendar_list(ctx: RunContext[AgentDeps], limit: int = 10, days_ahead: int = 14) -> str:
        """يعرض المواعيد الجاية في الكالندر."""
        client = _client(ctx)
        if client is None:
            return "جوجل مش متاح في الوضع الحالي."
        try:
            events = client.list_events(limit=limit, days_ahead=days_ahead)
        except Exception as exc:  # noqa: BLE001
            return _error_text(exc)
        if not events:
            return "مفيش مواعيد في الفترة دي."
        return "\n".join(
            f"- {event.get('start', '')} | {event.get('summary', '')}"
            + (f" | {event.get('location')}" if event.get("location") else "")
            + (f" | مع: {', '.join(event.get('attendees') or [])}" if event.get("attendees") else "")
            for event in events
        )

    @agent.tool
    def calendar_create_event(
        ctx: RunContext[AgentDeps],
        summary: str,
        start_iso: str,
        end_iso: str,
        description: str = "",
        attendees: list[str] | None = None,
        location: str = "",
    ) -> str:
        """يعمل موعد. start_iso و end_iso بصيغة 2026-12-14T10:00:00. محتاج موافقة."""
        if not (summary or "").strip():
            return "اكتب عنوان الموعد."
        if not start_iso or not end_iso:
            return "لازم وقت بداية ووقت نهاية."
        summary_line = f"موعد: {summary} من {start_iso} لـ {end_iso}"
        pending_id = request_action(
            ctx.deps.db,
            "calendar_event",
            ctx.deps.chat_id,
            summary_line,
            {
                "summary": summary,
                "start_iso": start_iso,
                "end_iso": end_iso,
                "description": description,
                "attendees": attendees or [],
                "location": location,
            },
        )
        return (
            f"محتاج موافقة قبل ما أعمل الموعد. الإجراء: {pending_id}\n"
            f"{summary_line}\n"
            + (f"مع: {', '.join(attendees or [])}\n" if attendees else "")
            + f"اكتب /confirm {pending_id} للموافقة، أو /cancel {pending_id} للإلغاء."
        )

    # ---------------- درايف ----------------
    @agent.tool
    def drive_list(ctx: RunContext[AgentDeps], query: str = "", limit: int = 10) -> str:
        """يعرض ملفات الدرايف. query اختياري بصيغة درايف (مثال: name contains 'cv')."""
        client = _client(ctx)
        if client is None:
            return "جوجل مش متاح في الوضع الحالي."
        try:
            files = client.list_files(query=query, limit=limit)
        except Exception as exc:  # noqa: BLE001
            return _error_text(exc)
        if not files:
            return "مفيش ملفات مطابقة."
        return "\n".join(
            f"- [{item.get('id')}] {item.get('name', '')} | {item.get('mime_type', '')} "
            f"| {item.get('modified', '')}"
            for item in files
        )

    @agent.tool
    def drive_download(
        ctx: RunContext[AgentDeps], file_id: str, filename: str = ""
    ) -> str:
        """بينزّل ملف من الدرايف جوه مساحة الشغل. ملفات جوجل بتتحول نص."""
        client = _client(ctx)
        if client is None:
            return "جوجل مش متاح في الوضع الحالي."
        root = ctx.deps.settings.workspace_dir
        name = (filename or "").strip() or f"{file_id}.bin"
        try:
            target = safe_join(root / "downloads", name)
        except PathBlocked as exc:
            return f"مرفوض: {exc}"
        try:
            result = client.download_file((file_id or "").strip(), target)
        except Exception as exc:  # noqa: BLE001
            return _error_text(exc)
        saved = Path(result.get("path") or target)
        return f"اتنزّل: {display_path(root, saved)} ({result.get('bytes', 0)} بايت)"
