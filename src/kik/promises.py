"""سجل الوعود: أي حاجة كيك بيقول إنه هيعملها بتتحول لوعد له وقت، وهو اللي بيلاحقه.

مفيش وعد بيتشال في السكات: لو مش هيتنفذ، لازم سبب، والسبب بيتكتب في ملفه عن نفسه.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from .config import Settings
from .db import Database, new_id

CHASE_ESCALATE_AFTER = 3

RELATIVE = re.compile(r"^\+\s*(\d+)\s*([mhd])$", re.IGNORECASE)
UNITS = {"m": "minutes", "h": "hours", "d": "days"}


class PromiseError(ValueError):
    pass


def _local_now(settings: Settings) -> datetime:
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo(settings.timezone))
    except Exception:  # noqa: BLE001
        return datetime.now()


def parse_due(value: str, settings: Settings) -> str:
    """بيحوّل 'موعد' لصيغة ISO. يقبل '+2h' أو '+3d' أو '2026-12-14T18:00'."""
    raw = (value or "").strip()
    if not raw:
        raise PromiseError("لازم تحدد وقت الوعد: '+2h' أو '2026-12-14T18:00'.")

    relative = RELATIVE.match(raw)
    if relative:
        amount, unit = int(relative.group(1)), relative.group(2).lower()
        moment = _local_now(settings) + timedelta(**{UNITS[unit]: amount})
        return moment.replace(microsecond=0).isoformat()

    try:
        moment = datetime.fromisoformat(raw)
    except ValueError:
        raise PromiseError(
            f"مش فاهم الوقت '{value}'. استخدم '+2h' أو '2026-12-14T18:00'."
        ) from None

    if moment.tzinfo is None:
        try:
            from zoneinfo import ZoneInfo

            moment = moment.replace(tzinfo=ZoneInfo(settings.timezone))
        except Exception:  # noqa: BLE001
            moment = moment.replace(tzinfo=timezone.utc)
    return moment.replace(microsecond=0).isoformat()


def human_due(due_at: str, settings: Settings) -> str:
    try:
        moment = datetime.fromisoformat(due_at)
    except ValueError:
        return due_at
    now = datetime.now(moment.tzinfo) if moment.tzinfo else datetime.now()
    delta = moment - now
    seconds = int(delta.total_seconds())
    if seconds < 0:
        hours = abs(seconds) // 3600
        if hours < 1:
            return f"فات من {abs(seconds) // 60} دقيقة"
        if hours < 48:
            return f"فات من {hours} ساعة"
        return f"فات من {hours // 24} يوم"
    if seconds < 3600:
        return f"بعد {seconds // 60} دقيقة"
    if seconds < 86400 * 2:
        return f"بعد {seconds // 3600} ساعة"
    return f"بعد {seconds // 86400} يوم"


class PromiseLedger:
    def __init__(self, db: Database, settings: Settings):
        self.db = db
        self.settings = settings

    def add(self, text: str, due: str, chat_id: str, why: str = "") -> dict[str, Any]:
        body = (text or "").strip()
        if not body:
            raise PromiseError("اكتب الوعد نفسه الأول.")
        due_at = parse_due(due, self.settings)
        promise_id = new_id("promise")
        self.db.add_promise(promise_id, chat_id, body, due_at, why)
        return self.db.get_promise(promise_id) or {}

    def list(self, status: str = "open") -> list[dict[str, Any]]:
        return self.db.list_promises(status)

    def done(self, promise_id: str, note: str = "") -> tuple[bool, str]:
        promise = self.db.get_promise((promise_id or "").strip())
        if not promise:
            return False, f"مفيش وعد بالرقم ده: {promise_id}"
        if promise["status"] != "open":
            return False, f"الوعد ده حالته {promise['status']} خلاص."
        self.db.update_promise(
            promise["id"],
            status="done",
            closed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            close_note=(note or "").strip(),
        )
        return True, f"تمام، الوعد اتنفذ: {promise['text'][:80]}"

    def drop(self, promise_id: str, reason: str, self_model=None) -> tuple[bool, str]:
        """إلغاء وعد لازم يكون بسببه، والسبب بيتكتب في ملف كيك عن نفسه."""
        promise = self.db.get_promise((promise_id or "").strip())
        if not promise:
            return False, f"مفيش وعد بالرقم ده: {promise_id}"
        if promise["status"] != "open":
            return False, f"الوعد ده حالته {promise['status']} خلاص."
        why = (reason or "").strip()
        if len(why) < 5:
            return False, "لازم سبب واضح (5 حروف على الأقل) قبل ما تلغي وعد."

        self.db.update_promise(
            promise["id"],
            status="dropped",
            closed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            close_note=why,
        )
        if self_model is not None:
            try:
                self_model.append(
                    "failures",
                    f"وعد ماأتنفذش: {promise['text'][:120]} - السبب: {why[:160]}",
                )
            except Exception:  # noqa: BLE001 - الملف مش مشكلة توقف الإلغاء
                pass
        return True, f"الوعد اتلغى بسببه، والسبب اتكتب في ملفي: {why[:80]}"

    def due(self, limit: int = 20) -> list[dict[str, Any]]:
        return self.db.due_promises(
            datetime.now(timezone.utc).isoformat(timespec="seconds"), limit=limit
        )

    def chase(self, self_model=None) -> list[dict[str, Any]]:
        """بيلاحق الوعود المستحقة: بيحطها في صندوق الوارد، وبيسجل المحاولة."""
        chased: list[dict[str, Any]] = []
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for promise in self.due():
            count = int(promise.get("chase_count") or 0) + 1
            self.db.update_promise(promise["id"], chase_count=count, last_chased_at=now)
            self.db.enqueue(
                promise["chat_id"],
                (
                    f"ده تذكير بوعدك: «{promise['text']}» كان مستحق {promise['due_at']}. "
                    "نفّذته؟ لو أيوه استخدم promise_done، ولو مش هينفع استخدم "
                    "promise_drop واكتب السبب."
                ),
                source="promise",
            )
            if count == CHASE_ESCALATE_AFTER and self_model is not None:
                try:
                    self_model.append(
                        "failures",
                        f"وعد متأخر 3 مرات: {promise['text'][:120]}",
                    )
                except Exception:  # noqa: BLE001
                    pass
            chased.append({**promise, "chase_count": count})
        return chased

    def format(self, rows: list[dict[str, Any]] | None = None, status: str = "open") -> str:
        rows = self.list(status) if rows is None else rows
        if not rows:
            return "مفيش وعود مفتوحة." if status == "open" else "مفيش حاجة."
        lines = []
        for promise in rows:
            due = human_due(promise["due_at"], self.settings)
            lines.append(
                "- {} | {} | {} | لاحقته {} مرة".format(
                    promise["id"],
                    promise["text"][:90],
                    due,
                    promise.get("chase_count") or 0,
                )
            )
        return "\n".join(lines)

    def stats(self) -> dict[str, int]:
        return self.db.promise_stats()
