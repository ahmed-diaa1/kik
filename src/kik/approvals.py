"""إجراءات بتغيّر حاجة بره اللابتوب: مابتنفذش غير بموافقة صريحة من الشات.

الوكيل بيقدر يطلب، ومابيقدرش يوافق. الموافقة بتيجي من صاحب البوت
بأمر /confirm في تليجرام (أو confirm في التيرمنال).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import Settings
from .db import Database, new_id
from .google_api import GoogleApiError

WRITE_KINDS = {"gmail_send", "gmail_draft", "calendar_event", "purchase", "meeting_join", "lms_upload", "publish_target"}

KIND_LABELS = {
    "gmail_send": "إرسال إيميل",
    "gmail_draft": "مسودة إيميل",
    "calendar_event": "إنشاء موعد في الكالندر",
    "purchase": "شراء",
    "meeting_join": "دخول اجتماع وتسجيله",
    "lms_upload": "رفع ملف على بوابة الكورس",
    "publish_target": "أول نشر على هدف جديد",
}


def request_action(
    db: Database, kind: str, chat_id: str, summary: str, payload: dict[str, Any]
) -> str:
    """بيسجل إجراء مستني موافقة، وبيرجع رقمه."""
    if kind not in WRITE_KINDS:
        raise ValueError(f"نوع إجراء مش معروف: {kind}")
    pending_id = new_id("act")
    db.add_pending(
        pending_id, kind, chat_id, summary, json.dumps(payload, ensure_ascii=False)
    )
    return pending_id


def describe(pending: dict[str, Any]) -> str:
    kind = KIND_LABELS.get(pending["kind"], pending["kind"])
    return f"{pending['id']} | {kind} | {pending['summary']} | {pending['status']}"


def format_pending(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "مفيش إجراءات مستنية موافقة."
    return "\n".join("- " + describe(row) for row in rows)


def cancel_pending(db: Database, pending_id: str) -> tuple[bool, str]:
    pending = db.get_pending((pending_id or "").strip())
    if not pending:
        return False, f"مفيش إجراء بالرقم ده: {pending_id}"
    if pending["status"] != "pending":
        return False, f"الإجراء ده حالته {pending['status']} خلاص، مفيش حاجة تتلغي."
    db.set_pending_status(pending["id"], "cancelled")
    return True, f"اتلغى: {pending['id']}"


def execute_pending(
    settings: Settings,
    db: Database,
    pending_id: str,
    google: Any = None,
) -> tuple[bool, str]:
    """بينفّذ إجراء بعد الموافقة. بيرجع (نجح؟, رسالة عربي)."""
    pending = db.get_pending((pending_id or "").strip())
    if not pending:
        return False, f"مفيش إجراء بالرقم ده: {pending_id}"
    if pending["status"] != "pending":
        return False, (
            f"الإجراء ده حالته {pending['status']} خلاص. "
            "لو عايز تعيده، اطلب من الوكيل يطلب واحد جديد."
        )

    kind = pending["kind"]
    try:
        payload = json.loads(pending["payload"] or "{}")
    except json.JSONDecodeError:
        db.set_pending_status(pending["id"], "failed")
        return False, "بيانات الإجراء بايظة، مافيش حاجة اتنفذت."

    if kind == "purchase":
        db.set_pending_status(pending["id"], "blocked")
        return False, (
            "الشراء لسه مش موصول في النسخة دي. الإجراء اتقفل من غير أي دفع: "
            "مفيش أي مزود دفع متوصل، ولا أي كارت محفوظ."
        )

    if kind == "publish_target":
        from .publisher import Publisher

        ok, message = Publisher(settings).approve(
            payload.get("item_id", ""), payload.get("folder", "")
        )
        db.set_pending_status(pending["id"], "done" if ok else "failed")
        return ok, message

    if kind == "lms_upload":
        from .lms import Item, build_portal, is_his_own_file

        client, error = build_portal(settings, payload.get("portal", ""))
        if client is None:
            db.set_pending_status(pending["id"], "failed")
            return False, error
        file_path = Path(payload.get("file", ""))
        if not is_his_own_file(settings, file_path):
            db.set_pending_status(pending["id"], "failed")
            return False, "الملف مش في مجلد الرفع بتاعه، مفيش رفع."
        assignment = Item(id="", title=payload.get("assignment", ""), kind="assignment")
        items, fetch_error = client.fetch()
        if not fetch_error:
            found = next(
                (row for row in items if row.title == assignment.title), assignment
            )
            assignment = found
        ok, message = client.upload(assignment, file_path)
        db.set_pending_status(pending["id"], "done" if ok else "failed")
        return ok, message

    if kind == "meeting_join":
        from .meetings import MeetingBot

        ok, message = MeetingBot(settings).join(
            payload.get("url", ""), int(payload.get("minutes", 60) or 60)
        )
        db.set_pending_status(pending["id"], "done" if ok else "failed")
        return ok, message

    if kind not in {"gmail_send", "gmail_draft", "calendar_event"}:
        db.set_pending_status(pending["id"], "failed")
        return False, f"نوع إجراء مش معروف: {kind}"

    if google is None:
        return False, "عميل جوجل مش متاح في الوضع الحالي، مافيش حاجة اتنفذت."

    try:
        if kind == "gmail_send":
            result = google.send_message(
                to=payload.get("to", ""),
                subject=payload.get("subject", ""),
                body=payload.get("body", ""),
                cc=payload.get("cc", ""),
            )
            db.set_pending_status(pending["id"], "done")
            return True, (
                f"الإيميل اتبعت لـ {result.get('to', payload.get('to', ''))}. "
                f"message id: {result.get('message_id', '؟')}"
            )

        if kind == "gmail_draft":
            result = google.create_draft(
                to=payload.get("to", ""),
                subject=payload.get("subject", ""),
                body=payload.get("body", ""),
                cc=payload.get("cc", ""),
            )
            db.set_pending_status(pending["id"], "done")
            return True, (
                f"المسودة اتعملت في الجيميل لـ {result.get('to', payload.get('to', ''))}. "
                f"draft id: {result.get('draft_id', '؟')}"
            )

        result = google.create_event(
            summary=payload.get("summary", ""),
            start_iso=payload.get("start_iso", ""),
            end_iso=payload.get("end_iso", ""),
            description=payload.get("description", ""),
            attendees=payload.get("attendees") or [],
            location=payload.get("location", ""),
        )
        db.set_pending_status(pending["id"], "done")
        return True, (
            f"الموعد اتعمل: {result.get('summary', '')} من "
            f"{result.get('start', '')}. event id: {result.get('event_id', '؟')}"
        )
    except GoogleApiError as exc:
        db.set_pending_status(pending["id"], "failed")
        return False, f"فشل: {exc}"
    except Exception as exc:  # noqa: BLE001
        db.set_pending_status(pending["id"], "failed")
        return False, f"فشل: {type(exc).__name__}: {exc}"
