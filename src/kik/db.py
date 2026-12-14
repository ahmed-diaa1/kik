"""كل الحالة اللي بتعيش بعد ما البوت يقفل: التاريخ، صندوق الوارد، الجوبات، مقترحات التعديل."""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS history (
    chat_id    TEXT PRIMARY KEY,
    payload    BLOB NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS inbox (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id    TEXT NOT NULL,
    prompt     TEXT NOT NULL,
    source     TEXT NOT NULL DEFAULT 'schedule',
    created_at TEXT NOT NULL,
    processed_at TEXT
);
CREATE TABLE IF NOT EXISTS followups (
    id         TEXT PRIMARY KEY,
    chat_id    TEXT NOT NULL,
    question   TEXT NOT NULL,
    asked_at   TEXT NOT NULL,
    due_at     TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'open',
    reasked_at TEXT
);
CREATE TABLE IF NOT EXISTS jobs (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    prompt     TEXT NOT NULL,
    chat_id    TEXT NOT NULL,
    schedule   TEXT NOT NULL,
    enabled    INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    last_fired_at TEXT
);
CREATE TABLE IF NOT EXISTS proposals (
    id         TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    reason     TEXT NOT NULL,
    files      TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'draft',
    gate_log   TEXT,
    diff       TEXT
);
CREATE TABLE IF NOT EXISTS pending (
    id         TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    kind       TEXT NOT NULL,
    chat_id    TEXT NOT NULL,
    summary    TEXT NOT NULL,
    payload    TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'pending'
);
CREATE TABLE IF NOT EXISTS turns (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL,
    chat_id    TEXT NOT NULL,
    route      TEXT NOT NULL,
    model      TEXT NOT NULL,
    attempt    INTEGER NOT NULL DEFAULT 0,
    ok         INTEGER NOT NULL DEFAULT 1,
    error      TEXT,
    usage      TEXT
);
CREATE TABLE IF NOT EXISTS promises (
    id             TEXT PRIMARY KEY,
    created_at     TEXT NOT NULL,
    chat_id        TEXT NOT NULL,
    text           TEXT NOT NULL,
    why            TEXT,
    due_at         TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'open',
    chase_count    INTEGER NOT NULL DEFAULT 0,
    last_chased_at TEXT,
    closed_at      TEXT,
    close_note     TEXT
);
CREATE TABLE IF NOT EXISTS attachments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id    TEXT NOT NULL,
    path       TEXT NOT NULL,
    kind       TEXT NOT NULL DEFAULT 'photo',
    created_at TEXT NOT NULL,
    sent_at    TEXT
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


class Database:
    """سكيوليت بسيط: اتصال قصير لكل عملية، فمفيش مشاكل بين الثريدات."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    # ---------- أساسيات ----------
    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        return conn

    def init(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(SCHEMA)

    # ---------- تاريخ المحادثة ----------
    def load_history(self, chat_id: str) -> list[Any]:
        from pydantic_ai.messages import ModelMessagesTypeAdapter

        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload FROM history WHERE chat_id = ?", (chat_id,)
            ).fetchone()
        if not row:
            return []
        try:
            return list(ModelMessagesTypeAdapter.validate_json(bytes(row["payload"])))
        except Exception:  # noqa: BLE001 - تاريخ بايظ مايوقفش البوت
            return []

    def save_history(self, chat_id: str, messages: list[Any], limit: int = 30) -> None:
        from pydantic_ai.messages import ModelMessagesTypeAdapter

        trimmed = list(messages)[-limit:] if limit > 0 else list(messages)
        payload = ModelMessagesTypeAdapter.dump_json(trimmed)
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO history(chat_id, payload, updated_at) VALUES(?,?,?) "
                "ON CONFLICT(chat_id) DO UPDATE SET payload=excluded.payload, updated_at=excluded.updated_at",
                (chat_id, payload, now_iso()),
            )

    def clear_history(self, chat_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM history WHERE chat_id = ?", (chat_id,))

    # ---------- صندوق الوارد (بيدخله المجدول) ----------
    # ---------- المتابعات: سؤال اتسأل ومستني رد ----------
    def add_followup(self, followup_id: str, chat_id: str, question: str, due_at: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO followups(id, chat_id, question, asked_at, due_at, status) VALUES(?,?,?,?,?,'open')",
                (followup_id, chat_id, question, now_iso(), due_at),
            )

    def due_followups(self, now: str) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM followups WHERE status='open' AND due_at <= ? ORDER BY due_at", (now,)
            ).fetchall()
        return [dict(row) for row in rows]

    def open_followups(self, chat_id: str) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM followups WHERE status='open' AND chat_id=? ORDER BY asked_at", (chat_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def close_followups(self, chat_id: str) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE followups SET status='answered' WHERE status='open' AND chat_id=?", (chat_id,)
            )
        return cur.rowcount or 0

    def mark_reasked(self, followup_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE followups SET status='asked_again', reasked_at=? WHERE id=?", (now_iso(), followup_id)
            )

    def enqueue(self, chat_id: str, prompt: str, source: str = "schedule") -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO inbox(chat_id, prompt, source, created_at) VALUES(?,?,?,?)",
                (chat_id, prompt, source, now_iso()),
            )
            return int(cur.lastrowid)

    def pending_inbox(self, limit: int = 5) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM inbox WHERE processed_at IS NULL ORDER BY id LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def mark_processed(self, inbox_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE inbox SET processed_at = ? WHERE id = ?", (now_iso(), inbox_id)
            )

    # ---------- الجوبات ----------
    def add_job(self, job_id: str, name: str, prompt: str, chat_id: str, schedule: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO jobs(id, name, prompt, chat_id, schedule, enabled, created_at)"
                " VALUES(?,?,?,?,?,1,?)",
                (job_id, name, prompt, chat_id, schedule, now_iso()),
            )

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(row) if row else None

    def list_jobs(self, include_disabled: bool = False) -> list[dict[str, Any]]:
        query = "SELECT * FROM jobs"
        if not include_disabled:
            query += " WHERE enabled = 1"
        query += " ORDER BY created_at DESC"
        with self._connect() as conn:
            rows = conn.execute(query).fetchall()
        return [dict(r) for r in rows]

    def disable_job(self, job_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("UPDATE jobs SET enabled = 0 WHERE id = ?", (job_id,))
            return cur.rowcount > 0

    def mark_fired(self, job_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE jobs SET last_fired_at = ? WHERE id = ?", (now_iso(), job_id))

    # ---------- مقترحات تطوير الذات ----------
    def add_proposal(
        self, proposal_id: str, reason: str, files: list[str], status: str = "draft"
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO proposals(id, created_at, reason, files, status) VALUES(?,?,?,?,?)",
                (proposal_id, now_iso(), reason, json.dumps(files, ensure_ascii=False), status),
            )

    def update_proposal(self, proposal_id: str, **fields: Any) -> None:
        if not fields:
            return
        allowed = {"status", "gate_log", "diff"}
        sets, values = [], []
        for key, value in fields.items():
            if key not in allowed:
                continue
            sets.append(f"{key} = ?")
            values.append(value)
        if not sets:
            return
        values.append(proposal_id)
        with self._lock, self._connect() as conn:
            conn.execute(f"UPDATE proposals SET {', '.join(sets)} WHERE id = ?", values)

    def get_proposal(self, proposal_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM proposals WHERE id = ?", (proposal_id,)
            ).fetchone()
        if not row:
            return None
        data = dict(row)
        data["files"] = json.loads(data["files"] or "[]")
        return data

    def list_proposals(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, created_at, reason, status FROM proposals ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ---------- إجراءات مستنية موافقة ----------
    def add_pending(
        self, pending_id: str, kind: str, chat_id: str, summary: str, payload: str
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO pending(id, created_at, kind, chat_id, summary, payload, status)"
                " VALUES(?,?,?,?,?,?,'pending')",
                (pending_id, now_iso(), kind, chat_id, summary, payload),
            )

    def get_pending(self, pending_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM pending WHERE id = ?", (pending_id,)).fetchone()
        return dict(row) if row else None

    def list_pending(self, status: str = "pending", limit: int = 10) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM pending WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def set_pending_status(self, pending_id: str, status: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE pending SET status = ? WHERE id = ?", (status, pending_id))

    # ---------- سجل الردود (مين رد على كل دور) ----------
    def log_turn(
        self,
        chat_id: str,
        route: str,
        model: str,
        attempt: int = 0,
        ok: bool = True,
        error: str = "",
        usage: str = "",
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO turns(ts, chat_id, route, model, attempt, ok, error, usage)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (now_iso(), chat_id, route, model, attempt, 1 if ok else 0, error, usage),
            )

    def recent_turns(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM turns ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def model_stats(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT model, route, count(*) AS n, sum(ok) AS ok_count,"
                " max(ts) AS last_ts FROM turns GROUP BY model, route"
                " ORDER BY n DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    # ---------- الوعود ----------
    def add_promise(
        self, promise_id: str, chat_id: str, text: str, due_at: str, why: str = ""
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO promises(id, created_at, chat_id, text, why, due_at, status)"
                " VALUES(?,?,?,?,?,?,'open')",
                (promise_id, now_iso(), chat_id, text, why, due_at),
            )

    def get_promise(self, promise_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM promises WHERE id = ?", (promise_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_promises(self, status: str = "open", limit: int = 50) -> list[dict[str, Any]]:
        query = "SELECT * FROM promises"
        params: list[Any] = []
        if status != "all":
            query += " WHERE status = ?"
            params.append(status)
        query += " ORDER BY due_at ASC LIMIT ?"
        params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

    def due_promises(self, now: str, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM promises WHERE status = 'open' AND due_at <= ?"
                " ORDER BY due_at ASC LIMIT ?",
                (now, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def update_promise(self, promise_id: str, **fields: Any) -> None:
        allowed = {
            "status",
            "chase_count",
            "last_chased_at",
            "closed_at",
            "close_note",
            "due_at",
            "text",
        }
        sets, values = [], []
        for key, value in fields.items():
            if key in allowed:
                sets.append(f"{key} = ?")
                values.append(value)
        if not sets:
            return
        values.append(promise_id)
        with self._lock, self._connect() as conn:
            conn.execute(f"UPDATE promises SET {', '.join(sets)} WHERE id = ?", values)

    def promise_stats(self) -> dict[str, int]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT status, count(*) AS n FROM promises GROUP BY status"
            ).fetchall()
        stats = {"open": 0, "done": 0, "dropped": 0, "late": 0}
        for row in rows:
            stats[row["status"]] = row["n"]
        return stats

    # ---------- مرفقات مستنية تتبعت ----------
    def add_attachment(self, chat_id: str, path: str, kind: str = "photo") -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO attachments(chat_id, path, kind, created_at) VALUES(?,?,?,?)",
                (chat_id, path, kind, now_iso()),
            )
            return int(cur.lastrowid)

    def pending_attachments(self, chat_id: str, limit: int = 5) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM attachments WHERE chat_id = ? AND sent_at IS NULL ORDER BY id LIMIT ?",
                (chat_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def mark_attachment_sent(self, attachment_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE attachments SET sent_at = ? WHERE id = ?", (now_iso(), attachment_id)
            )
