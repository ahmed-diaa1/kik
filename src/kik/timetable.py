"""جدول المحاضرات والتنبيهات: من صورة الجدول لنظام تذكير موثوق.

قاعدة الموثوقية (مهمة): التذكير مش بيروح في السكات.
- كل تذكير بيتسجل في `ledger` قبل ما يتبعت، فمفيش تذكير مكرر.
- ولو الجهاز كان مقفول وقت المحاضرة، أول ما يرجع بيقول له اللي فاته
  ("فاتك تنبيه محاضرة كذا الساعة كذا") — مرة واحدة، من غير لخبطة.
- الجدول نفسه محفوظ في SQLite، فإعادة التشغيل مش بتضيّعه.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

DAYS = ["السبت", "الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة"]
DAY_ALIASES = {
    "السبت": 0, "سبت": 0, "saturday": 0, "sat": 0,
    "الأحد": 1, "الاحد": 1, "أحد": 1, "احد": 1, "sunday": 1, "sun": 1,
    "الاثنين": 2, "الاتنين": 2, "اثنين": 2, "اتنين": 2, "monday": 2, "mon": 2,
    "الثلاثاء": 3, "الثلاث": 3, "ثلاثاء": 3, "tuesday": 3, "tue": 3,
    "الأربعاء": 4, "الاربعاء": 4, "أربعاء": 4, "اربعاء": 4, "wednesday": 4, "wed": 4,
    "الخميس": 5, "خميس": 5, "thursday": 5, "thu": 5,
    "الجمعة": 6, "جمعة": 6, "friday": 6, "fri": 6,
}
TIME_RE = re.compile(r"(\d{1,2})[:.](\d{2})\s*(?:-|–|—|to|ل|إلى)\s*(\d{1,2})[:.](\d{2})")
SINGLE_TIME_RE = re.compile(r"(\d{1,2})[:.](\d{2})")
DEFAULT_REMIND_MINUTES = 20
CATCHUP_HOURS = 12


@dataclass
class Entry:
    course: str
    day: int
    start: str  # HH:MM 24h
    end: str = ""
    place: str = ""
    id: int = 0
    remind_minutes: int = DEFAULT_REMIND_MINUTES

    @property
    def day_name(self) -> str:
        return DAYS[self.day] if 0 <= self.day < 7 else "؟"

    def label(self) -> str:
        when = f"{self.day_name} {self.start}" + (f"-{self.end}" if self.end else "")
        place = f" — {self.place}" if self.place else ""
        return f"{self.course} ({when}){place}"


def _minutes(value: str) -> int | None:
    match = SINGLE_TIME_RE.search(value or "")
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour * 60 + minute


def _hhmm(total: int) -> str:
    return f"{total // 60:02d}:{total % 60:02d}"


def day_index(raw: Any) -> int | None:
    if isinstance(raw, int) and 0 <= raw <= 6:
        return raw
    text = str(raw or "").strip().lower()
    if text.isdigit() and 0 <= int(text) <= 6:
        return int(text)
    return DAY_ALIASES.get(text)


def parse_entries(text: str) -> list[Entry]:
    """بيقرا الجدول من JSON أو من سطور مكتوبة: 'السبت 10:00-11:30 شبكات قاعة 4'."""
    raw = (text or "").strip()
    if not raw:
        return []
    entries: list[Entry] = []

    if raw.startswith("[") or raw.startswith("{"):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict):
            data = data.get("classes") or data.get("entries") or []
        if isinstance(data, list):
            for item in data:
                if not isinstance(item, dict):
                    continue
                day = day_index(item.get("day") or item.get("weekday") or item.get("اليوم"))
                start_minutes = _minutes(str(item.get("start") or item.get("from") or item.get("من") or ""))
                if day is None or start_minutes is None:
                    continue
                end_minutes = _minutes(str(item.get("end") or item.get("to") or item.get("إلى") or ""))
                entries.append(
                    Entry(
                        course=str(item.get("course") or item.get("name") or item.get("المادة") or "محاضرة").strip(),
                        day=day,
                        start=_hhmm(start_minutes),
                        end=_hhmm(end_minutes) if end_minutes is not None else "",
                        place=str(item.get("place") or item.get("room") or item.get("القاعة") or "").strip(),
                        remind_minutes=int(item.get("remind_minutes") or DEFAULT_REMIND_MINUTES),
                    )
                )
            return entries

    for line in raw.splitlines():
        clean = line.strip(" •-\t")
        if not clean:
            continue
        day = None
        for alias, index in sorted(DAY_ALIASES.items(), key=lambda pair: -len(pair[0])):
            if alias in clean.lower():
                day = index
                clean = re.sub(alias, " ", clean, flags=re.IGNORECASE)
                break
        if day is None:
            continue
        span = TIME_RE.search(clean)
        if span:
            start = _hhmm(int(span.group(1)) * 60 + int(span.group(2)))
            end = _hhmm(int(span.group(3)) * 60 + int(span.group(4)))
            rest = (clean[: span.start()] + " " + clean[span.end() :]).strip()
        else:
            single = SINGLE_TIME_RE.search(clean)
            if not single:
                continue
            start = _hhmm(int(single.group(1)) * 60 + int(single.group(2)))
            end = ""
            rest = (clean[: single.start()] + " " + clean[single.end() :]).strip()
        rest = re.sub(r"\s{2,}", " ", rest).strip(" -–—،,")
        if not rest:
            continue
        course = rest
        place = ""
        split = re.split(r"\s+(?:في|قاعة|ق\.|hall|room)\s*", rest, maxsplit=1)
        if len(split) == 2:
            course, place = split[0].strip(), split[1].strip()
        entries.append(Entry(course=course, day=day, start=start, end=end, place=place))
    return entries


class Timetable:
    """جدول محفوظ + سجل تنبيهات (عشان مفيش تذكير مكرر ولا تذكير ضايع)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS classes("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, course TEXT, day INTEGER,"
                " start TEXT, end TEXT, place TEXT, remind_minutes INTEGER)"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS ledger("
                " key TEXT PRIMARY KEY, kind TEXT, at TEXT, note TEXT)"
            )
            conn.commit()

    # ---------- الجدول ----------
    def replace(self, entries: Iterable[Entry]) -> int:
        with self._connect() as conn:
            conn.execute("DELETE FROM classes")
            count = 0
            for entry in entries:
                conn.execute(
                    "INSERT INTO classes(course, day, start, end, place, remind_minutes)"
                    " VALUES(?,?,?,?,?,?)",
                    (
                        entry.course,
                        entry.day,
                        entry.start,
                        entry.end,
                        entry.place,
                        entry.remind_minutes,
                    ),
                )
                count += 1
            conn.commit()
            return count

    def all(self) -> list[Entry]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM classes ORDER BY day, start"
            ).fetchall()
        return [
            Entry(
                id=int(row["id"]),
                course=str(row["course"]),
                day=int(row["day"]),
                start=str(row["start"]),
                end=str(row["end"] or ""),
                place=str(row["place"] or ""),
                remind_minutes=int(row["remind_minutes"] or DEFAULT_REMIND_MINUTES),
            )
            for row in rows
        ]

    def clear(self) -> int:
        return self.replace([])

    def format(self) -> str:
        entries = self.all()
        if not entries:
            return "مفيش جدول محفوظ. ابعت صورة الجدول أو اكتبه، وأنا أحفظه وأفكّرك."
        lines = ["جدولك المحفوظ:"]
        for day in range(7):
            day_entries = [entry for entry in entries if entry.day == day]
            if not day_entries:
                continue
            lines.append(f"{DAYS[day]}:")
            for entry in day_entries:
                span = entry.start + (f"-{entry.end}" if entry.end else "")
                place = f" — {entry.place}" if entry.place else ""
                lines.append(f"  - {span} {entry.course}{place}")
        return "\n".join(lines)

    # ---------- السجل ----------
    def was_sent(self, key: str) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT 1 FROM ledger WHERE key = ?", (key,)).fetchone()
        return row is not None

    def mark(self, key: str, kind: str, note: str = "") -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO ledger(key, kind, at, note) VALUES(?,?,?,?)",
                (key, kind, _now_iso(), note),
            )
            conn.commit()


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def store(settings: Any) -> Timetable:
    return Timetable(Path(getattr(settings, "data_dir", ".")) / "timetable.sqlite")


def _occurrence(entry: Entry, day_date, hour: int, minute: int) -> datetime:
    return datetime(day_date.year, day_date.month, day_date.day, hour, minute)


def next_class(entries: list[Entry], now: datetime) -> tuple[Entry, datetime] | None:
    """أقرب محاضرة جاية (بالتوقيت المحلي)."""
    best: tuple[Entry, datetime] | None = None
    for entry in entries:
        minutes = _minutes(entry.start)
        if minutes is None:
            continue
        for delta in range(0, 8):
            day = (now + timedelta(days=delta)).date()
            if day.weekday() is not None and _our_weekday(day) != entry.day:
                continue
            moment = _occurrence(entry, day, minutes // 60, minutes % 60)
            if moment <= now:
                continue
            if best is None or moment < best[1]:
                best = (entry, moment)
            break
    return best


def _our_weekday(day) -> int:
    """بيحوّل يوم الأسبوع بتاع بايثون (0=الاتنين) لترتيبنا (0=السبت)."""
    return (day.weekday() + 2) % 7


def due_reminders(
    entries: list[Entry],
    now: datetime,
    window_minutes: int = 5,
) -> list[tuple[Entry, datetime]]:
    """المحاضرات اللي وقت تذكيرها جاي خلال الشغل ده."""
    due: list[tuple[Entry, datetime]] = []
    for entry in entries:
        minutes = _minutes(entry.start)
        if minutes is None:
            continue
        moment = _occurrence(entry, now.date(), minutes // 60, minutes % 60)
        if _our_weekday(now.date()) != entry.day:
            continue
        remind_at = moment - timedelta(minutes=max(0, entry.remind_minutes))
        if remind_at <= now < moment and (now - remind_at) <= timedelta(minutes=window_minutes):
            due.append((entry, moment))
    return due


def missed_classes(
    entries: list[Entry],
    now: datetime,
    hours: int = CATCHUP_HOURS,
) -> list[tuple[Entry, datetime]]:
    """محاضرات بدأت في آخر كام ساعة (للجهاز اللي كان مقفول)."""
    missed: list[tuple[Entry, datetime]] = []
    for entry in entries:
        minutes = _minutes(entry.start)
        if minutes is None:
            continue
        for delta in range(0, 2):
            day = (now - timedelta(days=delta)).date()
            if _our_weekday(day) != entry.day:
                continue
            moment = _occurrence(entry, day, minutes // 60, minutes % 60)
            if moment <= now and (now - moment) <= timedelta(hours=hours):
                missed.append((entry, moment))
    return missed


def reminder_messages(settings: Any, now: datetime | None = None, window_minutes: int = 5) -> list[str]:
    """رسايل التذكير الجديدة (وبتتسجل في السجل عشان ماتتكررش)."""
    table = store(settings)
    entries = table.all()
    if not entries:
        return []
    moment = now or datetime.now()
    messages: list[str] = []
    for entry, when in due_reminders(entries, moment, window_minutes):
        key = f"remind:{entry.id}:{when.isoformat()}"
        if table.was_sent(key):
            continue
        table.mark(key, "remind", entry.label())
        left = int((when - moment).total_seconds() // 60)
        messages.append(
            f"تذكير: {entry.course} بعد {left} دقيقة"
            + (f" في {entry.place}" if entry.place else "")
            + f" (الساعة {entry.start})."
        )
    return messages


def catch_up_messages(settings: Any, now: datetime | None = None) -> list[str]:
    """اللي فات وهو مش شغال. بيتبعت مرة واحدة بس."""
    table = store(settings)
    entries = table.all()
    if not entries:
        return []
    moment = now or datetime.now()
    messages: list[str] = []
    for entry, when in missed_classes(entries, moment):
        key = f"missed:{entry.id}:{when.isoformat()}"
        if table.was_sent(key):
            continue
        table.mark(key, "missed", entry.label())
        messages.append(
            f"فاتك تنبيه: {entry.course} كان {entry.day_name} الساعة {entry.start}"
            + (f" في {entry.place}" if entry.place else "")
            + ". (كنت مش شغال وقتها، وده تنبيه متأخر.)"
        )
    return messages


def fire_timetable(db_path: str | None = None) -> bool:
    """بيتنفذ جوه المجدول: يبعت التذكيرات المستحقة + اللي فات مرة واحدة."""
    from .config import load_settings
    from .db import Database

    settings = load_settings()
    messages = reminder_messages(settings) + catch_up_messages(settings)

    # موجز الصبح اللي فات (لو الجهاز كان مقفول في وقته) بيتبعت هنا مرة واحدة
    from .brief import catch_up_brief

    late_brief = catch_up_brief(settings)
    if late_brief:
        messages.append(late_brief)
    if not messages:
        return False
    target = str(settings.owner_ids[0]) if settings.owner_ids else ""
    if not target:
        return False
    db = Database(Path(db_path) if db_path else settings.db_path)
    db.init()
    for message in messages:
        db.enqueue(
            target,
            "بلّغ صاحبك بالتذكير ده في سطر واحد، زي ما هو، من غير زيادة:\n" + message,
            source="timetable",
        )
    return True
