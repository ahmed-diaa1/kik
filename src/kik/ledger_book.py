"""دفتر شغل عام: بيع وشراء ومصروف ومخزون، مع قوالب جاهزة.

مصمّم لأي حد بيبيع حاجة صغيرة — مش مربوط بمزرعة ولا بمنتج معيّن. القالب
(بريست) بيغيّر الأسماء والوحدات بس، والحساب واحد للكل.

الأنواع:
    sale     بيع (دخل)
    expense  مصروف (خرج)
    stock    إضافة مخزون (كمية)
    metric   قياس (نافق، وزن، إنتاج...) — بيتعرض في التقرير من غير فلوس

كل الأرقام في SQLite في `data/ledger.sqlite`، والفلوس بعملة واحدة.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

KINDS = ("sale", "expense", "stock", "metric")
PRESETS_DIR = "presets"
DEFAULT_BOOK = "main"


@dataclass
class Entry:
    id: int
    book: str
    day: str
    kind: str
    item: str
    qty: float
    unit: str
    unit_price: float
    amount: float
    party: str = ""
    note: str = ""

    @property
    def label(self) -> str:
        bits = [self.day, self.item]
        if self.qty:
            bits.append(f"{self.qty:g} {self.unit}".strip())
        if self.amount:
            bits.append(f"{self.amount:g}")
        return " | ".join(bits)


def presets_dir(settings: Any = None) -> Path:
    if settings is not None:
        root = Path(getattr(settings, "repo_root", "."))
        return root / PRESETS_DIR
    return Path(PRESETS_DIR)


def load_presets(settings: Any = None) -> dict[str, dict[str, Any]]:
    """القوالب المتاحة (ملفات JSON في presets/). أي ملف تالف بيتخطى."""
    folder = presets_dir(settings)
    presets: dict[str, dict[str, Any]] = {}
    if not folder.exists():
        return presets
    for path in sorted(folder.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        name = str(data.get("name") or path.stem)
        data["name"] = name
        presets[name] = data
    return presets


def get_preset(name: str, settings: Any = None) -> dict[str, Any] | None:
    return load_presets(settings).get((name or "").strip().lower())


def format_presets(settings: Any = None) -> str:
    presets = load_presets(settings)
    if not presets:
        return "مفيش قوالب متاحة."
    lines = ["القوالب المتاحة (كلها عامة، وتقدر تعدّلها):"]
    for name, data in presets.items():
        title = data.get("title") or name
        units = "، ".join(data.get("units") or [])
        lines.append(f"- {name}: {title}" + (f" | الوحدات: {units}" if units else ""))
    return "\n".join(lines)


def _today() -> str:
    return date.today().isoformat()


class Book:
    def __init__(self, path: Path, book: str = DEFAULT_BOOK, currency: str = "EGP"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.book = book or DEFAULT_BOOK
        self.currency = (currency or "EGP").upper()
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS entries("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, book TEXT, day TEXT, kind TEXT,"
                " item TEXT, qty REAL, unit TEXT, unit_price REAL, amount REAL,"
                " party TEXT, note TEXT, created TEXT)"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS books("
                " name TEXT PRIMARY KEY, preset TEXT, currency TEXT, created TEXT)"
            )
            conn.commit()

    # ---------- إعداد ----------
    def use_preset(self, preset_name: str, settings: Any = None) -> tuple[bool, str]:
        preset = get_preset(preset_name, settings)
        if preset is None:
            return False, f"مفيش قالب اسمه {preset_name}. المتاح: " + "، ".join(
                load_presets(settings)
            )
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO books(name, preset, currency, created) VALUES(?,?,?,?)",
                (self.book, preset["name"], preset.get("currency", self.currency), _now()),
            )
            conn.commit()
        return True, f"الدفتر {self.book} بقى على قالب {preset.get('title') or preset['name']}."

    def preset(self, settings: Any = None) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT preset FROM books WHERE name = ?", (self.book,)
            ).fetchone()
        if row is None or not row["preset"]:
            return None
        return get_preset(str(row["preset"]), settings)

    # ---------- إضافة ----------
    def add(
        self,
        kind: str,
        item: str,
        qty: float = 0,
        unit: str = "",
        unit_price: float | None = None,
        amount: float | None = None,
        day: str = "",
        party: str = "",
        note: str = "",
    ) -> int:
        clean_kind = (kind or "").strip().lower()
        if clean_kind not in KINDS:
            raise ValueError(f"النوع لازم يكون واحد من: {'، '.join(KINDS)}")
        name = (item or "").strip()
        if not name:
            raise ValueError("اكتب اسم الصنف/البند")
        quantity = float(qty or 0)
        price = float(unit_price) if unit_price is not None else 0.0
        total = float(amount) if amount is not None else round(quantity * price, 2)
        if clean_kind in {"sale", "expense"} and total <= 0:
            raise ValueError("البيع والمصروف محتاجين مبلغ (أو كمية × سعر)")
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO entries(book, day, kind, item, qty, unit, unit_price, amount,"
                " party, note, created) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    self.book,
                    day or _today(),
                    clean_kind,
                    name,
                    quantity,
                    unit,
                    price,
                    total,
                    party,
                    note,
                    _now(),
                ),
            )
            conn.commit()
            return int(cursor.lastrowid)

    # ---------- قراءة ----------
    def _row(self, row: sqlite3.Row) -> Entry:
        return Entry(
            id=int(row["id"]),
            book=str(row["book"]),
            day=str(row["day"]),
            kind=str(row["kind"]),
            item=str(row["item"]),
            qty=float(row["qty"] or 0),
            unit=str(row["unit"] or ""),
            unit_price=float(row["unit_price"] or 0),
            amount=float(row["amount"] or 0),
            party=str(row["party"] or ""),
            note=str(row["note"] or ""),
        )

    def entries(
        self,
        start: str = "",
        end: str = "",
        kind: str = "",
        limit: int = 200,
    ) -> list[Entry]:
        sql = "SELECT * FROM entries WHERE book = ?"
        params: list[Any] = [self.book]
        if start:
            sql += " AND day >= ?"
            params.append(start)
        if end:
            sql += " AND day <= ?"
            params.append(end)
        if kind:
            sql += " AND kind = ?"
            params.append(kind.strip().lower())
        sql += " ORDER BY day DESC, id DESC LIMIT ?"
        params.append(max(1, limit))
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row(row) for row in rows]

    def totals(self, start: str = "", end: str = "") -> dict[str, float]:
        revenue = sum(entry.amount for entry in self.entries(start, end, "sale", limit=100000))
        cost = sum(entry.amount for entry in self.entries(start, end, "expense", limit=100000))
        profit = revenue - cost
        margin = (profit / revenue * 100) if revenue else 0.0
        return {
            "revenue": round(revenue, 2),
            "cost": round(cost, 2),
            "profit": round(profit, 2),
            "margin": round(margin, 1),
            "sales": len(self.entries(start, end, "sale", limit=100000)),
            "expenses": len(self.entries(start, end, "expense", limit=100000)),
        }

    def by_item(self, start: str = "", end: str = "", kind: str = "sale") -> list[tuple[str, float, float]]:
        buckets: dict[str, list[float]] = {}
        for entry in self.entries(start, end, kind, limit=100000):
            bucket = buckets.setdefault(entry.item, [0.0, 0.0])
            bucket[0] += entry.qty
            bucket[1] += entry.amount
        rows = [(item, round(qty, 2), round(amount, 2)) for item, (qty, amount) in buckets.items()]
        rows.sort(key=lambda row: row[2], reverse=True)
        return rows

    def stock(self) -> dict[str, float]:
        levels: dict[str, float] = {}
        for entry in self.entries(limit=100000):
            if entry.kind == "stock":
                levels[entry.item] = levels.get(entry.item, 0.0) + entry.qty
            elif entry.kind == "sale" and entry.qty:
                levels[entry.item] = levels.get(entry.item, 0.0) - entry.qty
        return {item: round(qty, 2) for item, qty in levels.items()}

    def metrics(self, start: str = "", end: str = "") -> list[tuple[str, float, str]]:
        return [
            (entry.item, entry.qty, entry.unit)
            for entry in self.entries(start, end, "metric", limit=1000)
        ]

    def report(self, start: str = "", end: str = "", settings: Any = None) -> str:
        totals = self.totals(start, end)
        period = f"{start or 'البداية'} → {end or _today()}"
        lines = [
            f"دفتر {self.book} ({period}) — {self.currency}",
            f"دخل: {totals['revenue']:g} | مصروف: {totals['cost']:g} | "
            f"صافي: {totals['profit']:g} | هامش: {totals['margin']:g}%",
        ]
        top = self.by_item(start, end, "sale")[:5]
        if top:
            lines.append("أعلى المبيعات:")
            for item, qty, amount in top:
                if qty:
                    lines.append(f"  - {item}: {qty:g} بـ{amount:g}")
                else:
                    lines.append(f"  - {item}: {amount:g}")
        else:
            lines.append("مفيش مبيعات مسجلة في الفترة دي.")
        expenses = self.by_item(start, end, "expense")[:5]
        if expenses:
            lines.append("أكبر المصاريف:")
            for item, qty, amount in expenses:
                lines.append(f"  - {item}: {amount:g}" + (f" ({qty:g})" if qty else ""))

        levels = self.stock()
        preset = self.preset(settings) or {}
        reorder = {
            str(item.get("name")): float(item.get("reorder_at") or 0)
            for item in (preset.get("stock_items") or [])
            if isinstance(item, dict)
        }
        if levels:
            lines.append("المخزون:")
            for item, qty in sorted(levels.items()):
                flag = ""
                if item in reorder and qty <= reorder[item]:
                    flag = f" ⚠️ اطلب منه (الحد {reorder[item]:g})"
                lines.append(f"  - {item}: {qty:g}{flag}")
        metrics = self.metrics(start, end)
        if metrics:
            lines.append("قياسات:")
            for item, value, unit in metrics[:10]:
                lines.append(f"  - {item}: {value:g} {unit}".rstrip())
        return "\n".join(lines)


def period_bounds(period: str, today: date | None = None) -> tuple[str, str]:
    """'اليوم' / 'الشهر' / 'الأسبوع' / 'الكل' → (من، إلى)"""
    now = today or date.today()
    key = (period or "").strip().lower()
    if key in {"اليوم", "today"}:
        return now.isoformat(), now.isoformat()
    if key in {"الأسبوع", "اسبوع", "week"}:
        return (now - timedelta(days=6)).isoformat(), now.isoformat()
    if key in {"الشهر", "شهر", "month"}:
        return now.replace(day=1).isoformat(), now.isoformat()
    if key in {"السنة", "سنة", "year"}:
        return now.replace(month=1, day=1).isoformat(), now.isoformat()
    return "", now.isoformat()


def book(settings: Any, name: str = DEFAULT_BOOK) -> Book:
    return Book(
        Path(getattr(settings, "data_dir", ".")) / "ledger.sqlite",
        book=name,
        currency=str(getattr(settings, "spend_currency", "EGP") or "EGP"),
    )


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")
