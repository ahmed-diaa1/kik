"""حلقة المذاكرة: تكرار متباعد على مادة صاحب الحساب نفسه.

الطريقة: SM-2 مبسّطة (زي أنكي). كل كارت ليه فاصل بالأيام وسهولة، وكل تقييم
بيغيّرهم:
    again (غلط)  → الفاصل يرجع ليوم، والسهولة تقل
    hard         → الفاصل يزيد شوية
    good         → الفاصل × السهولة
    easy         → الفاصل × السهولة × 1.3

الكروت بتتولد من مادة هو مفهرسها فعلاً (فصول/فقرات) أو بيكتبها بنفسه.
مفيش شبكة ولا موديل مطلوب للتكرار نفسه.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

GRADES = {"again": 0.0, "hard": 0.6, "good": 1.0, "easy": 1.3}
MIN_EASE = 1.3
MAX_EASE = 2.8
DEFAULT_EASE = 2.5
DEFAULT_LIMIT = 10
STUDY_CRON_DEFAULT = "0 19 * * *"


@dataclass
class Card:
    id: int
    deck: str
    front: str
    back: str
    source: str
    due_at: str
    interval_days: float
    ease: float
    reps: int
    lapses: int

    def line(self) -> str:
        return f"[{self.id}] ({self.deck}) {self.front}"


def _now() -> datetime:
    return datetime.now()


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


class StudyStore:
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
                "CREATE TABLE IF NOT EXISTS cards("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, deck TEXT, front TEXT,"
                " back TEXT, source TEXT, created TEXT, due_at TEXT,"
                " interval_days REAL DEFAULT 0, ease REAL DEFAULT 2.5,"
                " reps INTEGER DEFAULT 0, lapses INTEGER DEFAULT 0,"
                " last_reviewed TEXT)"
            )
            conn.commit()

    # ---------- إضافة ----------
    def add(self, deck: str, front: str, back: str, source: str = "") -> int:
        front = (front or "").strip()
        back = (back or "").strip()
        if not front or not back:
            raise ValueError("الكارت محتاج سؤال وإجابة")
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id FROM cards WHERE deck = ? AND front = ?", (deck, front)
            ).fetchone()
            if existing is not None:
                return int(existing["id"])
            cursor = conn.execute(
                "INSERT INTO cards(deck, front, back, source, created, due_at)"
                " VALUES(?,?,?,?,?,?)",
                (deck, front, back, source, _iso(_now()), _iso(_now())),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def add_many(self, cards: list[tuple[str, str, str]], deck: str, source: str = "") -> int:
        count = 0
        for front, back in [(item[0], item[1]) for item in cards]:
            self.add(deck, front, back, source)
            count += 1
        return count

    # ---------- قراءة ----------
    def _row_to_card(self, row: sqlite3.Row) -> Card:
        return Card(
            id=int(row["id"]),
            deck=str(row["deck"]),
            front=str(row["front"]),
            back=str(row["back"]),
            source=str(row["source"] or ""),
            due_at=str(row["due_at"] or ""),
            interval_days=float(row["interval_days"] or 0),
            ease=float(row["ease"] or DEFAULT_EASE),
            reps=int(row["reps"] or 0),
            lapses=int(row["lapses"] or 0),
        )

    def get(self, card_id: int) -> Card | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
        return self._row_to_card(row) if row else None

    def due(self, now: datetime | None = None, limit: int = DEFAULT_LIMIT, deck: str = "") -> list[Card]:
        moment = now or _now()
        sql = "SELECT * FROM cards WHERE due_at <= ?"
        params: list[Any] = [_iso(moment)]
        if deck:
            sql += " AND deck = ?"
            params.append(deck)
        sql += " ORDER BY due_at LIMIT ?"
        params.append(max(1, limit))
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_card(row) for row in rows]

    def all(self, deck: str = "") -> list[Card]:
        sql = "SELECT * FROM cards"
        params: list[Any] = []
        if deck:
            sql += " WHERE deck = ?"
            params.append(deck)
        sql += " ORDER BY deck, id"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_card(row) for row in rows]

    def decks(self) -> list[tuple[str, int]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT deck, count(*) AS n FROM cards GROUP BY deck ORDER BY deck"
            ).fetchall()
        return [(str(row["deck"]), int(row["n"])) for row in rows]

    def stats(self, now: datetime | None = None) -> dict[str, Any]:
        moment = now or _now()
        cards = self.all()
        due = self.due(moment, limit=10000)
        return {
            "total": len(cards),
            "due": len(due),
            "decks": dict(self.decks()),
            "lapses": sum(card.lapses for card in cards),
        }

    # ---------- تقييم ----------
    def review(self, card_id: int, grade: str, now: datetime | None = None) -> tuple[Card | None, str]:
        card = self.get(card_id)
        if card is None:
            return None, f"مفيش كارت بالرقم {card_id}"
        key = (grade or "").strip().lower()
        if key not in GRADES:
            return None, "التقييم يكون: again / hard / good / easy"
        moment = now or _now()

        ease = card.ease or DEFAULT_EASE
        interval = card.interval_days or 0.0
        lapses = card.lapses

        if key == "again":
            interval = 1.0
            ease = max(MIN_EASE, ease - 0.2)
            lapses += 1
        else:
            factor = GRADES[key]
            if interval <= 0:
                interval = 1.0 if key == "hard" else 2.0
            else:
                interval = interval * (ease * factor if key != "hard" else 1.2)
            if key == "easy":
                ease = min(MAX_EASE, ease + 0.1)
            elif key == "hard":
                ease = max(MIN_EASE, ease - 0.05)
            interval = max(1.0, round(interval, 1))

        due_at = _iso(moment + timedelta(days=interval))
        with self._connect() as conn:
            conn.execute(
                "UPDATE cards SET interval_days = ?, ease = ?, reps = reps + 1,"
                " lapses = ?, due_at = ?, last_reviewed = ? WHERE id = ?",
                (interval, ease, lapses, due_at, _iso(moment), card_id),
            )
            conn.commit()
        updated = self.get(card_id)
        if updated is None:
            return None, "الكارت مش موجود بعد التحديث"
        when = "بكرة" if interval <= 1 else f"بعد {interval:g} يوم"
        return updated, f"تمام. الكارت هيرجع {when}."


def store(settings: Any) -> StudyStore:
    return StudyStore(Path(getattr(settings, "data_dir", ".")) / "study.sqlite")


# ---------------- توليد كروت من مادة حقيقية ----------------
_WORD_RE = re.compile(r"[\w\u0600-\u06FF]{4,}")


def cards_from_text(text: str, limit: int = 8) -> list[tuple[str, str]]:
    """كروت "املأ الفراغ" من جمل المادة نفسها (من غير موديل).

    بياخد كل جملة فيها كلمة مفتاحية، ويحوّلها لسؤال بفراغ وإجابة.
    """
    sentences = [
        part.strip()
        for part in re.split(r"(?<=[\.\!\?؟۔])\s+|\n+", text or "")
        if len(part.strip()) > 40
    ]
    cards: list[tuple[str, str]] = []
    for sentence in sentences:
        words = [word for word in _WORD_RE.findall(sentence) if word not in {"the", "and", "that"}]
        if len(words) < 3:
            continue
        # أطول كلمة غالبًا هي المفتاح (اسم/مصطلح)
        keyword = max(words, key=len)
        blanked = sentence.replace(keyword, "____", 1)
        if blanked == sentence:
            continue
        cards.append((blanked, keyword))
        if len(cards) >= limit:
            break
    return cards


def cards_from_document(settings: Any, document: str, deck: str = "", limit: int = 8) -> tuple[int, str]:
    """بيسحب كروت من ملف مفهرس (PDF/DOCX/نص) بالفهرس المحلي."""
    from .doc_index import open_index

    index = open_index(settings)
    row = index.resolve(document)
    if row is None:
        return 0, f"مفيش ملف مفهرس بالاسم ده: {document}"
    hits = index.search(row.name, doc=row.id, limit=limit * 3)
    text = "\n".join(citation.text for citation in hits) if hits else ""
    if not text.strip():
        # مفيش نتايج بحث؟ ناخد أول مقاطع الملف
        with index._connect() as conn:  # noqa: SLF001 - قراءة مباشرة للمقاطع
            rows = conn.execute(
                "SELECT text FROM chunks WHERE doc_id = ? ORDER BY ord LIMIT ?", (row.id, limit * 3)
            ).fetchall()
        text = "\n".join(str(item["text"]) for item in rows)
    pairs = cards_from_text(text, limit=limit)
    if not pairs:
        return 0, "مفيش جمل كفاية في الملف أعمل منها كروت."
    added = store(settings).add_many(pairs, deck or row.name, source=row.name)
    return added, f"عملت {added} كارت من {row.name}."


def format_due(cards: list[Card], reveal: bool = False) -> str:
    if not cards:
        return "مفيش كروت مستحقة دلوقتي. تمام."
    lines = [f"عندك {len(cards)} كارت مستحق:"]
    for card in cards:
        lines.append(card.line())
        if reveal:
            lines.append(f"    الإجابة: {card.back}")
    if not reveal:
        lines.append("لما تخلص، قيّم كل كارت: study_grade (again/hard/good/easy).")
    return "\n".join(lines)


def fire_study(db_path: str | None = None) -> bool:
    """بيتنفذ جوه المجدول: يفتكره بالكروت المستحقة مرة واحدة في اليوم."""
    from .config import load_settings
    from .db import Database

    settings = load_settings()
    cards = store(settings).due(limit=5)
    if not cards:
        return False
    target = str(settings.owner_ids[0]) if settings.owner_ids else ""
    if not target:
        return False
    db = Database(Path(db_path) if db_path else settings.db_path)
    db.init()
    db.enqueue(
        target,
        "افتكر صاحبك بحلقة المذاكرة بكروت قليلة (5 بالكتير)، وسيب الباقي لما يطلب:\n"
        + format_due(cards),
        source="study",
    )
    return True
