"""المتابعة: سؤال كيك سأله لصاحبه ومستني رد.

القاعدة: سؤال واحد، إعادة واحدة بعد المدة، وبعدها يتقفل بالسكات. مفيش
مطاردة مستمرة، ومفيش سؤال بيتكرر تلات مرات.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .config import Settings
from .db import Database, new_id
from .notify import send_telegram

DEFAULT_MINUTES = 180


def _now(settings: Settings) -> datetime:
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo(settings.timezone))
    except Exception:  # noqa: BLE001
        return datetime.now()


def ask_owner(
    settings: Settings,
    db: Database,
    question: str,
    minutes: int = DEFAULT_MINUTES,
    send: bool = True,
) -> tuple[bool, str]:
    """بيسأل صاحبه ويسجل السؤال كمتابعة مفتوحة."""
    text = (question or "").strip()
    if not text:
        return False, "السؤال فاضي."
    due = (_now(settings) + timedelta(minutes=max(5, int(minutes)))).isoformat()
    followup_id = new_id("followup")
    db.init()
    db.add_followup(followup_id, _chat_id(settings), text, due)
    if not send:
        return True, "اتسجل (من غير إرسال)."
    ok, message = send_telegram(settings, text)
    return ok, message


def _chat_id(settings: Settings) -> str:
    return str(settings.owner_ids[0]) if settings.owner_ids else "local"


def due_reasks(db: Database, settings: Settings) -> list[dict[str, Any]]:
    return db.due_followups(_now(settings).isoformat())


def reask_text(question: str) -> str:
    return f"لسه مستني ردك على: {question}\nلو مش مهم دلوقتي، قوللي وأنا أقفلها."


def close_on_reply(db: Database, chat_id: str) -> int:
    """أي رسالة من صاحبه بتقفل المتابعات المفتوحة — لأن الرد وصل."""
    return db.close_followups(str(chat_id))


def format_open(db: Database, chat_id: str | None = None) -> str:
    rows = db.open_followups(chat_id) if chat_id else []
    if not rows:
        return "مفيش متابعات مفتوحة."
    return "\n".join(f"- {row['question'][:80]} (مستحق {row['due_at'][:16]})" for row in rows)
