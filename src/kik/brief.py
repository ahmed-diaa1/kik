"""موجز الصبح: اللي محتاج يعرفه قبل ما يبدأ يومه، من بيانات حقيقية بس.

القاعدة: كل سطر في الموجز لازم يكون جاي من حاجة محفوظة فعلاً (الجدول،
الوعود، الموافقات المستنية، طابور الأوفلاين). لو مفيش حاجة، السطر بيتشال
بدل ما نكتب كلام عام يملأ الفراغ.
"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .timetable import DAYS, store as timetable_store

WEEKDAYS = DAYS  # نفس ترتيب الجدول: السبت أول الأسبوع


def _our_weekday(day: date) -> int:
    return (day.weekday() + 2) % 7


def _arabic_date(day: date) -> str:
    months = [
        "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
        "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر",
    ]
    return f"{WEEKDAYS[_our_weekday(day)]} {day.day} {months[day.month - 1]} {day.year}"


def _ledger(settings: Any) -> sqlite3.Connection:
    path = Path(getattr(settings, "data_dir", ".")) / "timetable.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.execute(
        "CREATE TABLE IF NOT EXISTS ledger(key TEXT PRIMARY KEY, kind TEXT, at TEXT, note TEXT)"
    )
    conn.commit()
    return conn


def was_sent(settings: Any, key: str) -> bool:
    with _ledger(settings) as conn:
        return conn.execute("SELECT 1 FROM ledger WHERE key = ?", (key,)).fetchone() is not None


def mark_sent(settings: Any, key: str, kind: str = "brief", note: str = "") -> None:
    with _ledger(settings) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO ledger(key, kind, at, note) VALUES(?,?,?,?)",
            (key, kind, datetime.now().isoformat(timespec="seconds"), note),
        )
        conn.commit()


def _classes_today(settings: Any, today: date) -> list[str]:
    entries = timetable_store(settings).all()
    lines = []
    for entry in entries:
        if entry.day != _our_weekday(today):
            continue
        span = entry.start + (f"-{entry.end}" if entry.end else "")
        place = f" في {entry.place}" if entry.place else ""
        lines.append(f"  - {span} {entry.course}{place}")
    return lines


def _promises(settings: Any) -> list[str]:
    try:
        from .db import Database
        from .promises import PromiseLedger

        db = Database(Path(getattr(settings, "db_path")))
        db.init()
        rows = PromiseLedger(db, settings).list("open")
    except Exception:  # noqa: BLE001 - الموجز مايقعش لو الوعود مش متاحة
        return []
    lines = []
    for row in rows[:5]:
        text = str(row.get("text", "") or "")
        due = str(row.get("due_at", "") or "")
        if not text:
            continue
        lines.append(f"  - {text}" + (f" (مستحق {due[:16]})" if due else ""))
    return lines


def _pending_actions(settings: Any) -> list[str]:
    try:
        from .approvals import describe
        from .db import Database

        db = Database(Path(getattr(settings, "db_path")))
        db.init()
        rows = db.list_pending(limit=5)
    except Exception:  # noqa: BLE001
        return []
    lines = []
    for row in rows:
        try:
            lines.append(f"  - {describe(row)}")
        except Exception:  # noqa: BLE001
            lines.append(f"  - {row.get('summary') or row.get('kind') or 'إجراء'}")
    return lines


def _offline_queue(settings: Any) -> list[str]:
    try:
        from .offline import OfflineQueue, queue_path

        count = OfflineQueue(queue_path(settings)).count()
    except Exception:  # noqa: BLE001
        return []
    if not count:
        return []
    return [f"  - {count} شغلة مستنية لما النت يرجع (run.py offline)"]


def build_brief(settings: Any, today: date | None = None, late: bool = False) -> str:
    """نص الموجز. بيرجع سلسلة واحدة جاهزة للبعت."""
    day = today or date.today()
    head = f"صباح الخير. النهارده {_arabic_date(day)}."
    if late:
        head += " (الموجز ده متأخر، لأني كنت مش شغال في وقته.)"

    sections: list[tuple[str, list[str]]] = [
        ("محاضرات النهارده", _classes_today(settings, day)),
        ("وعود مفتوحة", _promises(settings)),
        ("حاجات مستنية موافقتك", _pending_actions(settings)),
        ("شغل مستني النت", _offline_queue(settings)),
    ]
    body = [head]
    for title, lines in sections:
        if lines:
            body.append(f"{title}:")
            body.extend(lines)

    if len(body) == 1:
        body.append("مفيش محاضرات ولا وعود ولا حاجات مستنية. يوم فاضي، استغله.")
    return "\n".join(body)


def fire_brief(db_path: str | None = None) -> bool:
    """بيتنفذ جوه المجدول: يبعت موجز الصبح مرة واحدة في اليوم."""
    from .config import load_settings
    from .db import Database

    settings = load_settings()
    today = date.today()
    key = f"brief:{today.isoformat()}"
    if was_sent(settings, key):
        return False
    text = build_brief(settings, today)
    target = str(settings.owner_ids[0]) if settings.owner_ids else ""
    if not target:
        return False
    db = Database(Path(db_path) if db_path else settings.db_path)
    db.init()
    db.enqueue(
        target,
        "بلّغ صاحبك بموجز الصبح ده زي ما هو، من غير زيادة ولا شرح:\n" + text,
        source="brief",
    )
    mark_sent(settings, key, "brief", text[:200])
    return True


def brief_hour(settings: Any) -> int:
    """ساعة الموجز من الإعداد (cron: دقيقة ساعة ...). لو مش مفهومة، 8."""
    cron = (getattr(settings, "brief_cron", "") or "").strip().split()
    if len(cron) >= 2 and cron[1].isdigit():
        hour = int(cron[1])
        if 0 <= hour <= 23:
            return hour
    return 8


def catch_up_brief(settings: Any, now: datetime | None = None) -> str:
    """لو وقت الموجز عدّى والجهاز كان مقفول، بيتبعت متأخر — مرة واحدة."""
    moment = now or datetime.now()
    if moment.hour < brief_hour(settings):
        return ""  # لسه بدري، الموجز بيتسجل في وقته
    today = moment.date()
    key = f"brief:{today.isoformat()}"
    if was_sent(settings, key):
        return ""
    text = build_brief(settings, today, late=True)
    mark_sent(settings, key, "brief-late", text[:200])
    return text
