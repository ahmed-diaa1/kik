"""رجوع (undo): الكيك يقدر يرجّع آخر حاجة عملها بنفسه.

اللي بيتسجل: كل تعديل بيعمله الوكيل على ملف في مساحة شغله، وكل إدخال في
دفتر الشغل، وكل إدخال/مسح في الذاكرة، وكل كارت مذاكرة.

طريقة العمل: قبل التعديل بنحفظ الحالة القديمة (أو "ماكانش موجود")، و`undo_last`
بيرجّعها. الرجوع **مش** بيمسح آثار حاجة اتبعتت برّه (رسالة، إيميل، نشر):
دي مابتترجعش، والكود بيقول كده صريح بدل ما يوهم.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

UNDOABLE = ("file_write", "file_delete", "book_entry", "memory_add", "memory_forget", "study_card")
NOT_UNDOABLE = ("message", "email", "publish", "upload", "payment")


@dataclass
class Action:
    id: int
    kind: str
    target: str
    before: str
    created: str
    undone: bool

    def label(self) -> str:
        return f"#{self.id} {self.kind}: {self.target} ({self.created[11:19]})"


class UndoLog:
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
                "CREATE TABLE IF NOT EXISTS actions("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, target TEXT,"
                " before TEXT, created TEXT, undone INTEGER DEFAULT 0)"
            )
            conn.commit()

    def record(self, kind: str, target: str, before: str | None = None) -> int:
        if kind not in UNDOABLE:
            raise ValueError(f"النوع ده مش قابل للرجوع: {kind}")
        payload = json.dumps({"exists": before is not None, "content": before}, ensure_ascii=False)
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO actions(kind, target, before, created) VALUES(?,?,?,?)",
                (kind, target, payload, _now()),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def last(self, kind: str = "") -> Action | None:
        sql = "SELECT * FROM actions WHERE undone = 0"
        params: list[Any] = []
        if kind:
            sql += " AND kind = ?"
            params.append(kind)
        sql += " ORDER BY id DESC LIMIT 1"
        with self._connect() as conn:
            row = conn.execute(sql, params).fetchone()
        return self._row(row) if row else None

    def recent(self, limit: int = 10) -> list[Action]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM actions WHERE undone = 0 ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._row(row) for row in rows]

    def _row(self, row: sqlite3.Row) -> Action:
        return Action(
            id=int(row["id"]),
            kind=str(row["kind"]),
            target=str(row["target"]),
            before=str(row["before"] or "{}"),
            created=str(row["created"] or ""),
            undone=bool(row["undone"]),
        )

    def mark_undone(self, action_id: int) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE actions SET undone = 1 WHERE id = ?", (action_id,))
            conn.commit()


def log(settings: Any) -> UndoLog:
    return UndoLog(Path(getattr(settings, "data_dir", ".")) / "undo.sqlite")


# ---------------- الربط بالتعديلات ----------------
def record_file_write(settings: Any, path: Path, content: str) -> None:
    """قبل الكتابة: احفظ القديم (أو إنه ماكانش موجود)."""
    try:
        before = path.read_text(encoding="utf-8") if path.exists() else None
    except (OSError, UnicodeDecodeError):
        before = None
    log(settings).record("file_write", str(path), before)


def record_file_delete(settings: Any, path: Path) -> None:
    try:
        before = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        before = None
    log(settings).record("file_delete", str(path), before)


def record_memory(settings: Any, kind: str, entry_id: str, before: str | None = None) -> None:
    log(settings).record("memory_add" if before is None else "memory_forget", entry_id, before)


def record_memory_forget(settings: Any, entry: Any) -> None:
    """قبل مسح إدخال ذاكرة: احفظ كل حقوله عشان الرجوع يرجّعه زي ما كان."""
    payload = json.dumps(
        {
            "id": getattr(entry, "id", ""),
            "kind": getattr(entry, "kind", "life"),
            "text": getattr(entry, "text", ""),
            "date": getattr(entry, "date", ""),
            "source": getattr(entry, "source", ""),
            "people": list(getattr(entry, "people", []) or []),
            "tags": list(getattr(entry, "tags", []) or []),
        },
        ensure_ascii=False,
    )
    log(settings).record("memory_forget", str(getattr(entry, "id", "")), payload)


def record_book(settings: Any, entry_id: int) -> None:
    log(settings).record("book_entry", str(entry_id), None)


def record_study(settings: Any, card_id: int) -> None:
    log(settings).record("study_card", str(card_id), None)


# ---------------- الرجوع ----------------
def undo_last(settings: Any) -> tuple[bool, str]:
    """بيرجّع آخر تعديل. بيرجع (نجح؟، رسالة)."""
    shelf = log(settings)
    action = shelf.last()
    if action is None:
        return False, "مفيش حاجة أعملها رجوع."

    payload = {}
    try:
        payload = json.loads(action.before)
    except json.JSONDecodeError:
        payload = {}

    if action.kind == "file_write":
        target = Path(action.target)
        try:
            if payload.get("exists"):
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(str(payload.get("content", "")), encoding="utf-8")
                message = f"رجّعت الملف لحالته السابقة: {target.name}"
            else:
                target.unlink(missing_ok=True)
                message = f"شلت الملف اللي كنت كتبته: {target.name}"
        except OSError as exc:
            return False, f"مش قادر أرجّع الملف: {exc}"
    elif action.kind == "file_delete":
        target = Path(action.target)
        try:
            if not payload.get("exists"):
                return False, "النسخة القديمة مش محفوظة، مش هقدر أرجّعه."
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(payload.get("content", "")), encoding="utf-8")
            message = f"رجّعت الملف الممسوح: {target.name}"
        except OSError as exc:
            return False, f"مش قادر أرجّع الملف: {exc}"
    elif action.kind == "book_entry":
        from .ledger_book import book

        shelf_book = book(settings)
        with shelf_book._connect() as conn:  # noqa: SLF001 - حذف سطر واحد
            cursor = conn.execute("DELETE FROM entries WHERE id = ?", (int(action.target),))
            conn.commit()
        if cursor.rowcount == 0:
            return False, "القيد مش موجود خلاص."
        message = f"شلت قيد دفتر الشغل #{action.target}"
    elif action.kind == "study_card":
        from .study import store as study_store

        with study_store(settings)._connect() as conn:  # noqa: SLF001
            conn.execute("DELETE FROM cards WHERE id = ?", (int(action.target),))
            conn.commit()
        message = f"شلت كارت المذاكرة #{action.target}"
    elif action.kind in {"memory_add", "memory_forget"}:
        from .life_memory import LifeMemory

        memory = LifeMemory(settings)
        if action.kind == "memory_add":
            ok, note = memory.forget(action.target)
            if not ok:
                return False, note
            message = f"شلت إدخال الذاكرة {action.target}"
        else:
            # القيد متخزّن ملفوف: {"exists": true, "content": "<json>"}
            inner = payload.get("content") if isinstance(payload, dict) else None
            data = {}
            if isinstance(inner, str):
                try:
                    data = json.loads(inner)
                except json.JSONDecodeError:
                    data = {}
            text = str(data.get("text", "")).strip()
            if not text:
                return False, "نص الإدخال الممسوح مش محفوظ، مش هقدر أرجّعه."
            ok, note = memory.add(
                str(data.get("kind") or "life"),
                text,
                source=str(data.get("source") or "undo"),
                people=list(data.get("people") or []),
                tags=list(data.get("tags") or []),
                when=str(data.get("date") or ""),
            )
            if not ok:
                return False, note
            message = f"رجّعت إدخال الذاكرة: {text[:40]}"
    else:
        return False, f"نوع مش مدعوم في الرجوع: {action.kind}"

    shelf.mark_undone(action.id)
    return True, message + " (الرجوع بيغطي تعديلات الكيك نفسه بس، مش حاجة اتبعتت برّه.)"


def format_log(settings: Any, limit: int = 10) -> str:
    actions = log(settings).recent(limit)
    if not actions:
        return "سجل الرجوع فاضي."
    lines = ["آخر التعديلات القابلة للرجوع:"]
    for action in actions:
        lines.append("- " + action.label())
    lines.append("قول 'رجّع آخر حاجة' وأنا أنفّذ.")
    return "\n".join(lines)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")
