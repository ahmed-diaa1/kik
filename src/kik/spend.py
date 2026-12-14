"""سقف الصرف اليومي: رقم صلب، ومش بالكلام.

القاعدة: أي صرف (شراء، حجز، اشتراك) لازم يعدي على `check` الأول:
- لو المبلغ أكبر من سقف اليوم المتبقي → مرفوض، ومفيش استثناءات "بس المرة دي".
- كل صرف بيُسجل في `spend.sqlite` بمبلغه وسببه ووقته، والسقف بيتحسب من
  السجل، مش من عداد في الرام بيروح مع إعادة التشغيل.
- العملة واحدة (الجنيه المصري افتراضيًا) ومفيش تحويل عملات تلقائي: لو مبلغ
  بعملة تانية، بيترفض لحد ما يتحدد سعره، بدل ما نخمّن.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

DEFAULT_CURRENCY = "EGP"
DEFAULT_LIMIT = 0.0  # صفر = مفيش صرف مسموح خالص لحد ما صاحب الحساب يحدد


@dataclass
class Spend:
    id: int
    amount: float
    currency: str
    purpose: str
    at: str
    approved: bool


def _now() -> datetime:
    return datetime.now()


class SpendLedger:
    def __init__(self, path: Path, limit: float = DEFAULT_LIMIT, currency: str = DEFAULT_CURRENCY):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.limit = float(limit or 0)
        self.currency = (currency or DEFAULT_CURRENCY).upper()
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS spends("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, amount REAL, currency TEXT,"
                " purpose TEXT, at TEXT, approved INTEGER, note TEXT)"
            )
            conn.commit()

    # ---------- قراءة ----------
    def spent_today(self, day: date | None = None) -> float:
        today = (day or date.today()).isoformat()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(amount), 0) AS total FROM spends"
                " WHERE approved = 1 AND substr(at, 1, 10) = ?",
                (today,),
            ).fetchone()
        return float(row["total"] or 0)

    def remaining(self, day: date | None = None) -> float:
        return max(0.0, self.limit - self.spent_today(day))

    def history(self, limit: int = 20) -> list[Spend]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM spends ORDER BY id DESC LIMIT ?", (max(1, limit),)
            ).fetchall()
        return [
            Spend(
                id=int(row["id"]),
                amount=float(row["amount"] or 0),
                currency=str(row["currency"] or self.currency),
                purpose=str(row["purpose"] or ""),
                at=str(row["at"] or ""),
                approved=bool(row["approved"]),
            )
            for row in rows
        ]

    # ---------- قرار ----------
    def check(self, amount: float, currency: str = "", purpose: str = "") -> tuple[bool, str]:
        """يقبل أو يرفض قبل أي صرف. بيرجع (مسموح؟، رسالة)."""
        try:
            value = float(amount)
        except (TypeError, ValueError):
            return False, "المبلغ مش رقم."
        if value <= 0:
            return False, "المبلغ لازم يكون أكبر من صفر."
        wanted = (currency or self.currency).upper()
        if wanted != self.currency:
            return False, (
                f"المبلغ بعملة {wanted} والسقف محسوب بـ{self.currency}. "
                "مش هحوّل من عندي — قول المبلغ بـ" + self.currency + " أو حدّد سعره."
            )
        if self.limit <= 0:
            return False, (
                "مفيش سقف صرف محدد، فمفيش صرف مسموح. "
                "صاحب الحساب يحدد السقف الأول (run.py spend set 500)."
            )
        remaining = self.remaining()
        if value > remaining:
            return False, (
                f"مرفوض: {value:g} {self.currency} أكبر من المتبقي النهارده "
                f"({remaining:g} من {self.limit:g} {self.currency})."
            )
        return True, (
            f"مسموح: {value:g} {self.currency}"
            + (f" لـ{purpose}" if purpose else "")
            + f". هيتبقى {remaining - value:g} {self.currency} النهارده."
        )

    def record(self, amount: float, purpose: str, approved: bool = True, note: str = "") -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO spends(amount, currency, purpose, at, approved, note)"
                " VALUES(?,?,?,?,?,?)",
                (
                    float(amount),
                    self.currency,
                    purpose,
                    _now().isoformat(timespec="seconds"),
                    1 if approved else 0,
                    note,
                ),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def spend(self, amount: float, purpose: str, currency: str = "") -> tuple[bool, str]:
        """فحص + تسجيل في خطوة واحدة. الرفض بيتسجل كمان (للشفافية)."""
        ok, message = self.check(amount, currency, purpose)
        try:
            value = float(amount)
        except (TypeError, ValueError):
            value = 0.0
        self.record(value, purpose, approved=ok, note="" if ok else message)
        return ok, message

    def undo_last(self) -> tuple[bool, str]:
        """يرجّع آخر صرف مسجل (لو اتسجل بالغلط)."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM spends ORDER BY id DESC LIMIT 1").fetchone()
            if row is None:
                return False, "مفيش صرف متسجل."
            conn.execute("DELETE FROM spends WHERE id = ?", (row["id"],))
            conn.commit()
        return True, (
            f"اتشال آخر صرف من السجل: {float(row['amount'] or 0):g} "
            f"{row['currency']} — {row['purpose']}"
        )

    def report(self, day: date | None = None) -> str:
        today = day or date.today()
        spent = self.spent_today(today)
        if self.limit <= 0:
            head = "مفيش سقف صرف محدد (يعني مفيش صرف مسموح)."
        else:
            head = (
                f"سقف النهارده {self.limit:g} {self.currency} | "
                f"اتصرف {spent:g} | فاضل {self.remaining(today):g}"
            )
        rows = self.history(limit=5)
        if not rows:
            return head + "\nمفيش عمليات مسجلة."
        lines = [head, "آخر العمليات:"]
        for item in rows:
            mark = "تم" if item.approved else "مرفوض"
            lines.append(f"- [{mark}] {item.amount:g} {item.currency} — {item.purpose} ({item.at[11:16]})")
        return "\n".join(lines)


def ledger(settings: Any) -> SpendLedger:
    return SpendLedger(
        Path(getattr(settings, "data_dir", ".")) / "spend.sqlite",
        limit=float(getattr(settings, "daily_spend_limit", 0) or 0),
        currency=str(getattr(settings, "spend_currency", DEFAULT_CURRENCY) or DEFAULT_CURRENCY),
    )
