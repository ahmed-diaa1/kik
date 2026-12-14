"""القراءة الراجعة: كيك يقول فهم إيه من الكلام، ويستنى تأكيد، قبل ما ينفّذ.

الكلام المتفرّغ من صوت فيه غلط، وخصوصًا في اللهجة. فالطلب اللي فيه فعل
مش بيرجع (ابعت، امسح، احجز، انشر…) بيتوقف خطوة: "فهمت إنك عايز كذا، صح؟"
وبيتنفّذ بس لما صاحب الحساب يقول أيوه.
"""
from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# أفعال بتعدّل حاجة برّه، أو بتكلّف فلوس: دي اللي لازم تتأكد قبلها
CONSEQUENTIAL = (
    "ابعت", "ابعث", "رسل", "كلم", "اتصل", "امسح", "احذف", "شيل", "الغي",
    "انشر", "ارفع", "احجز", "اشتري", "ادفع", "حوّل", "حول", "سجّل", "سجل",
    "عدّل", "غير", "بدّل", "اعمل", "انشئ", "أنشئ", "الغِ", "ألغِ",
    "send", "delete", "remove", "publish", "upload", "book", "buy", "pay",
    "transfer", "install", "uninstall", "cancel", "schedule", "post",
)

YES_WORDS = {
    "أيوه", "ايوه", "أيوة", "ايوة", "آه", "اه", "أه", "ماشي", "تمام", "صح",
    "بالظبط", "أكيد", "اكيد", "يلا", "نفّذ", "نفذ", "yes", "y", "ok", "okay",
    "sure", "correct",
}
NO_WORDS = {
    "لأ", "لا", "لأه", "غلط", "مش كده", "مش صح", "مش عايز", "بلاش", "استنى",
    "استني", "no", "n", "nope", "wrong", "cancel",
}

STALE_MINUTES = 15


def needs_readback(text: str, low_confidence: bool = False) -> bool:
    """الطلب ده محتاج تأكيد؟ (فعل مؤثر، أو تفريغ مش واثق فيه)"""
    clean = (text or "").strip()
    if not clean:
        return False
    if low_confidence:
        return True
    lowered = clean.lower()
    return any(word in lowered for word in CONSEQUENTIAL)


def parse_reply(reply: str) -> str:
    """'أيوه' / 'لأ' / 'مش واضح'"""
    clean = (reply or "").strip().lower().strip(".!؟?، ")
    if not clean:
        return "unclear"
    words = clean.split()
    if clean in NO_WORDS or (words and words[0] in NO_WORDS):
        return "no"
    if clean in YES_WORDS or (words and words[0] in YES_WORDS):
        return "yes"
    return "unclear"


@dataclass
class Pending:
    id: int
    chat_id: str
    text: str
    created_at: float

    def age_minutes(self) -> float:
        return (time.time() - self.created_at) / 60


class ReadbackStore:
    """آخر طلب مستني تأكيد، لكل شات."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS pending_readback("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT,"
                " text TEXT, meta TEXT, created_at REAL)"
            )
            conn.commit()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path))
        conn.row_factory = sqlite3.Row
        return conn

    def save(self, chat_id: str, text: str, meta: dict[str, Any] | None = None) -> int:
        with self._connect() as conn:
            conn.execute("DELETE FROM pending_readback WHERE chat_id = ?", (chat_id,))
            cursor = conn.execute(
                "INSERT INTO pending_readback(chat_id, text, meta, created_at) VALUES(?,?,?,?)",
                (chat_id, text, json.dumps(meta or {}, ensure_ascii=False), time.time()),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def latest(self, chat_id: str) -> Pending | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM pending_readback WHERE chat_id = ? ORDER BY id DESC LIMIT 1",
                (chat_id,),
            ).fetchone()
        if row is None:
            return None
        return Pending(
            id=int(row["id"]),
            chat_id=str(row["chat_id"]),
            text=str(row["text"]),
            created_at=float(row["created_at"] or 0),
        )

    def clear(self, chat_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM pending_readback WHERE chat_id = ?", (chat_id,))
            conn.commit()

    def resolve(self, chat_id: str, reply: str) -> tuple[str, Pending | None]:
        """يرجّع (verdict، الطلب المستني). verdict: yes / no / stale / none / unclear"""
        pending = self.latest(chat_id)
        if pending is None:
            return "none", None
        if pending.age_minutes() > STALE_MINUTES:
            self.clear(chat_id)
            return "stale", pending
        verdict = parse_reply(reply)
        if verdict == "no":
            self.clear(chat_id)
        elif verdict == "yes":
            self.clear(chat_id)
        return verdict, pending


def store(settings: Any) -> ReadbackStore:
    return ReadbackStore(Path(getattr(settings, "data_dir", ".")) / "readback.sqlite")


def format_readback(text: str, intent: str = "") -> str:
    """رسالة التأكيد قبل التنفيذ."""
    body = (text or "").strip()
    lines = ["قبل ما أنفّذ، ده اللي فهمته من كلامك:"]
    lines.append(f"«{body}»")
    if intent:
        lines.append(intent)
    lines.append("صح كده؟ رد بـ «أيوه» وأنفّذ، أو «لأ» وأسيبها.")
    return "\n".join(lines)


def low_confidence(avg_logprob: float | None, no_speech: float | None = None) -> bool:
    """التفريغ مش واثق؟ (نفس مقياس whisper)"""
    if avg_logprob is not None and avg_logprob < -0.7:
        return True
    if no_speech is not None and no_speech > 0.6:
        return True
    return False
