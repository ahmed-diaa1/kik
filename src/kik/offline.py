"""الوضع الأوفلاين: إيه اللي شغال من غير نت، وإيه اللي مستني لما النت يرجع.

القاعدة: أي حاجة محتاجة الشبكة تقول "محتاج نت" على طول بدل ما تعلّق أو
تفشل في السكات. وأي شغل مجدول (كشّاف، نشر، رسالة) بيتسجل في طابور، ولما
الاتصال يرجع بيتنفّذ لوحده.

الفحص بيستخدم socket مباشر (مش HTTP) عشان يبقى سريع ومايتعلقش، وبيتكاش
لـ 45 ثانية عشان مايبقاش في فحص مع كل أداة.
"""
from __future__ import annotations

import json
import os
import socket
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

DISABLE_ENV = "KIK_OFFLINE"
PROBES: tuple[tuple[str, int], ...] = (("1.1.1.1", 443), ("8.8.8.8", 443))
CACHE_SECONDS = 45
DEFAULT_TIMEOUT = 0.6

_state: dict[str, Any] = {"online": None, "checked": 0.0, "reason": ""}


def reset_cache() -> None:
    _state.update(online=None, checked=0.0, reason="")


def manual_offline() -> bool:
    return os.getenv(DISABLE_ENV, "").strip() == "1"


def _probe(timeout: float = DEFAULT_TIMEOUT) -> bool:
    """محاولة فتح اتصال TCP بسيط. أي نجاح = فيه نت."""
    for host, port in PROBES:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


@dataclass(frozen=True)
class NetState:
    online: bool
    reason: str
    manual: bool = False

    @property
    def label(self) -> str:
        return "فيه نت" if self.online else "مفيش نت"


def is_online(
    settings: Any = None,
    force: bool = False,
    probe: Callable[[], bool] | None = None,
) -> NetState:
    """حالة الاتصال دلوقتي (متكاشة). KIK_OFFLINE=1 بيقفلها بالإيد."""
    if manual_offline():
        return NetState(False, f"مقفول بالإعداد ({DISABLE_ENV}=1)", manual=True)
    now = time.monotonic()
    cached = _state.get("online")
    if not force and cached is not None and now - float(_state["checked"]) < CACHE_SECONDS:
        return NetState(bool(cached), str(_state["reason"]))

    timeout = float(getattr(settings, "net_timeout_seconds", DEFAULT_TIMEOUT) or DEFAULT_TIMEOUT)
    check = probe or (lambda: _probe(timeout))
    try:
        ok = bool(check())
    except Exception:  # noqa: BLE001 - أي خطأ في الفحص = مفيش نت
        ok = False
    reason = "" if ok else "مفيش اتصال بالإنترنت"
    _state.update(online=ok, checked=now, reason=reason)
    return NetState(ok, reason)


# ---------- الموديل المحلي ----------
def host_port(url: str) -> tuple[str, int]:
    """'http://localhost:11434/v1' -> ('localhost', 11434)"""
    raw = (url or "").strip()
    if "//" in raw:
        raw = raw.split("//", 1)[1]
    raw = raw.split("/", 1)[0]
    host, _, port = raw.partition(":")
    host = host or "localhost"
    try:
        number = int(port or 11434)
    except ValueError:
        number = 11434
    return host, number


def port_open(host: str, port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def local_model_ready(settings: Any) -> tuple[bool, str]:
    """Ollama شغال على الجهاز؟ (ده اللي بيخلّي الوكيل يشتغل من غير نت)."""
    base = getattr(settings, "ollama_base_url", "http://localhost:11434/v1")
    host, port = host_port(base)
    name = getattr(settings, "local_model", "ollama:qwen2.5:3b")
    if port_open(host, port):
        return True, f"Ollama شغال على {host}:{port} ({name})"
    return False, (
        f"Ollama مش شغال على {host}:{port}. سطّبه من ollama.com وشغّله، "
        f"وبعدها نزّل الموديل: ollama pull {name.split(':', 1)[-1]}"
    )


# ---------- إمكانيات الأوفلاين ----------
def _has_module(name: str) -> bool:
    try:
        __import__(name)
        return True
    except Exception:  # noqa: BLE001
        return False


def capabilities(settings: Any) -> list[tuple[str, bool, str]]:
    """قايمة (الحاجة، شغالة أوفلاين؟، ملاحظة) — بتتطبع في doctor."""
    from .providers import is_stub, provider_available

    net = is_online(settings)
    rows: list[tuple[str, bool, str]] = []

    rows.append(("الذاكرة والملفات", True, "محلية بالكامل، مفتوحة دايمًا"))

    local_ok, local_note = local_model_ready(settings)
    rows.append(("الموديل المحلي", local_ok, local_note))

    cloud = getattr(settings, "model", "")
    if is_stub(cloud):
        rows.append(("الموديل السحابي", False, "AGENT_MODEL=stub (موديل وهمي للاختبار)"))
    else:
        key_ok = provider_available(cloud)
        rows.append(
            (
                "الموديل السحابي",
                key_ok and net.online,
                f"{cloud}: " + ("المفتاح موجود" if key_ok else "مفيش مفتاح")
                + ("، والنت شغال" if net.online else "، ومحتاج نت"),
            )
        )

    embedder_ok = False
    embedder_note = "fastembed مش متسطب (pip install -r requirements-embeddings.txt)"
    try:
        from .embeddings import Embedder

        embedder_ok, embedder_note = Embedder().available()
    except Exception as exc:  # noqa: BLE001
        embedder_note = f"فشل الفحص: {type(exc).__name__}"
    rows.append(
        (
            "البحث في الذاكرة بالمعنى",
            embedder_ok,
            embedder_note + ("" if embedder_ok else " — البحث بالكلمات شغال عادي"),
        )
    )

    try:
        from .stt_local import status as stt_status

        stt = stt_status(settings)
        note = f"{stt['model']} محلي"
        if stt["loaded"]:
            note += " (محمّل في الرام دلوقتي)"
        rows.append(("تفريغ الصوت", stt["available"], stt["note"] if not stt["available"] else note))
    except Exception as exc:  # noqa: BLE001
        rows.append(("تفريغ الصوت", False, f"فشل الفحص: {type(exc).__name__}"))

    backend = (getattr(settings, "voice_backend", "edge") or "edge").lower()
    if backend in {"none", "off", ""}:
        rows.append(("الرد الصوتي", False, "مقفول (VOICE_BACKEND=none)"))
    elif backend == "piper":
        try:
            from .audio_local import voice_ready

            ready, note = voice_ready(settings)
            rows.append(("الرد الصوتي", ready, "piper محلي (أوفلاين)" if ready else note))
        except Exception as exc:  # noqa: BLE001
            rows.append(("الرد الصوتي", False, f"فشل الفحص: {type(exc).__name__}"))
    elif backend == "edge":
        rows.append(("الرد الصوتي", net.online, "edge-tts محتاج نت (بيتحوّل نص لو مفيش)"))
    elif backend == "openai":
        rows.append(("الرد الصوتي", net.online, "OpenAI TTS محتاج نت"))
    else:
        rows.append(("الرد الصوتي", False, f"محرك مش معروف: {backend}"))

    rows.append(("البحث في الويب", net.online and bool(getattr(settings, "allow_web", True)),
                 "محتاج نت" if net.online else "مفيش نت دلوقتي"))
    rows.append(("تليجرام", net.online and bool(getattr(settings, "telegram_token", "")),
                 "محتاج نت عشان البوت يستقبل ويبعت"))
    rows.append(("جوجل (درايف/كاليدر/جيميل)", net.online and bool(getattr(settings, "google_configured", False)),
                 "محتاج نت"))
    try:
        from .docx_engine import status as docx_status
        from .pdf_engine import status as pdf_status

        pdf_ok = pdf_status()["available"]
        word_ok = docx_status()["available"]
        from .slides_sheets import status as deck_status

        decks = deck_status()
        parts = []
        if pdf_ok:
            parts.append("PDF")
        if word_ok:
            parts.append("Word")
        if decks["pptx"]:
            parts.append("PowerPoint")
        if decks["xlsx"]:
            parts.append("Excel")
        rows.append(
            (
                "مستندات (PDF/Word)",
                bool(parts),
                "، ".join(parts) + " شغال محلي" if parts else "المحركات مش متسطبة",
            )
        )
    except Exception as exc:  # noqa: BLE001
        rows.append(("مستندات (PDF/Word)", False, f"فشل الفحص: {type(exc).__name__}"))

    rows.append(("النشر والرفع", net.online, "محتاج نت"))
    return rows


def summary(settings: Any) -> str:
    """سطرين لـ doctor: إيه اللي شغال أوفلاين دلوقتي."""
    net = is_online(settings)
    rows = capabilities(settings)
    working = [name for name, ok, _ in rows if ok]
    missing = [(name, note) for name, ok, note in rows if not ok]
    head = f"أوفلاين دلوقتي: {net.label}" + (" (مقفول بالإيد)" if net.manual else "")
    lines = [head]
    lines.append("  شغال من غير نت: " + ("، ".join(working) if working else "(مفيش)"))
    for name, note in missing:
        lines.append(f"  مش شغال دلوقتي: {name} — {note}")
    queue = OfflineQueue(queue_path(settings))
    pending = queue.count()
    if pending:
        lines.append(f"  مستني في الطابور: {pending} شغلة هتتنفّذ لما النت يرجع")
    return "\n".join(lines)


# ---------- طابور المؤجّل ----------
def queue_path(settings: Any) -> Path:
    return Path(getattr(settings, "data_dir", ".")) / "offline.sqlite"


@dataclass
class Deferred:
    id: int
    kind: str
    payload: dict[str, Any]
    note: str
    created: str
    attempts: int
    last_error: str


class OfflineQueue:
    """شغل اتحاول يتنفّذ ومقدرش بسبب النت. بيتنفّذ أول ما الاتصال يرجع."""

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
                "CREATE TABLE IF NOT EXISTS deferred("
                " id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " kind TEXT NOT NULL, payload TEXT, note TEXT,"
                " created TEXT, attempts INTEGER DEFAULT 0,"
                " last_error TEXT DEFAULT '', done_at TEXT)"
            )
            conn.commit()

    def add(self, kind: str, payload: dict[str, Any] | None = None, note: str = "") -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO deferred(kind, payload, note, created) VALUES(?,?,?,?)",
                (kind, json.dumps(payload or {}, ensure_ascii=False), note, _now()),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def pending(self, limit: int = 50) -> list[Deferred]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM deferred WHERE done_at IS NULL ORDER BY id LIMIT ?", (limit,)
            ).fetchall()
        items: list[Deferred] = []
        for row in rows:
            try:
                payload = json.loads(row["payload"] or "{}")
            except json.JSONDecodeError:
                payload = {}
            items.append(
                Deferred(
                    id=int(row["id"]),
                    kind=str(row["kind"]),
                    payload=payload,
                    note=str(row["note"] or ""),
                    created=str(row["created"] or ""),
                    attempts=int(row["attempts"] or 0),
                    last_error=str(row["last_error"] or ""),
                )
            )
        return items

    def count(self) -> int:
        with self._connect() as conn:
            return int(
                conn.execute("SELECT count(*) FROM deferred WHERE done_at IS NULL").fetchone()[0]
            )

    def done(self, item_id: int) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE deferred SET done_at = ? WHERE id = ?", (_now(), item_id))
            conn.commit()

    def failed(self, item_id: int, error: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE deferred SET attempts = attempts + 1, last_error = ? WHERE id = ?",
                (error[:300], item_id),
            )
            conn.commit()

    def drop(self, item_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM deferred WHERE id = ?", (item_id,))
            conn.commit()
            return cursor.rowcount > 0

    def drain(
        self,
        handlers: dict[str, Callable[[dict[str, Any]], tuple[bool, str]]],
        limit: int = 20,
    ) -> tuple[int, list[str]]:
        """بينفّذ اللي في الطابور. بيرجع (عدد اللي خلص، رسايل)."""
        finished = 0
        messages: list[str] = []
        for item in self.pending(limit=limit):
            handler = handlers.get(item.kind)
            if handler is None:
                self.failed(item.id, f"مفيش معالج للنوع {item.kind}")
                messages.append(f"#{item.id} {item.kind}: مفيش معالج")
                continue
            try:
                ok, message = handler(item.payload)
            except Exception as exc:  # noqa: BLE001
                ok, message = False, f"{type(exc).__name__}: {exc}"
            if ok:
                self.done(item.id)
                finished += 1
                messages.append(f"#{item.id} {item.kind}: تمام")
            else:
                self.failed(item.id, message)
                messages.append(f"#{item.id} {item.kind}: فشل ({message[:80]})")
        return finished, messages


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def defer(settings: Any, kind: str, payload: dict[str, Any] | None = None, note: str = "") -> int:
    return OfflineQueue(queue_path(settings)).add(kind, payload, note)


def defer_if_offline(
    settings: Any,
    kind: str,
    payload: dict[str, Any] | None = None,
    note: str = "",
    force: bool = False,
) -> bool:
    """لو مفيش نت: يسجّل الشغلة ويقول True. لو فيه نت: False وخلاص."""
    if not force and is_online(settings).online:
        return False
    defer(settings, kind, payload, note)
    return True


def format_queue(settings: Any) -> str:
    queue = OfflineQueue(queue_path(settings))
    items = queue.pending()
    net = is_online(settings)
    if not items:
        return f"الطابور فاضي. الحالة: {net.label}."
    lines = [f"مستني {len(items)} شغلة (الحالة: {net.label}):"]
    for item in items:
        tried = f" | حاول {item.attempts} مرة" if item.attempts else ""
        error = f" | آخر خطأ: {item.last_error[:60]}" if item.last_error else ""
        lines.append(f"- #{item.id} {item.kind} {item.note}{tried}{error}")
    return "\n".join(lines)


# ---------- المعالجات الافتراضية ----------
def default_handlers(settings: Any) -> dict[str, Callable[[dict[str, Any]], tuple[bool, str]]]:
    """إيه اللي بيتنفّذ لما النت يرجع."""

    def run_scout(payload: dict[str, Any]) -> tuple[bool, str]:
        from .scout import fire_scout

        ok = fire_scout(str(getattr(settings, "db_path", "")) or None)
        return ok, "الكشّاف اشتغل" if ok else "الكشّاف فشل تاني"

    def run_publish(payload: dict[str, Any]) -> tuple[bool, str]:
        from .publisher import fire_publish

        item_id = str(payload.get("item_id", ""))
        if not item_id:
            return False, "مفيش رقم العنصر"
        ok = fire_publish(item_id, str(getattr(settings, "db_path", "")) or None)
        return ok, "النشر اتنفّذ" if ok else "النشر فشل تاني"

    def inbox(payload: dict[str, Any]) -> tuple[bool, str]:
        from .db import Database

        target = str(payload.get("chat_id") or "")
        if not target:
            owners = getattr(settings, "owner_ids", ())
            target = str(owners[0]) if owners else ""
        if not target:
            return False, "مفيش شات أعرف أبعتله"
        db = Database(Path(getattr(settings, "db_path")))
        db.init()
        db.enqueue(target, str(payload.get("prompt", "")), source="offline")
        return True, "اتحط في صندوق الوارد"

    def run_competitor(payload: dict[str, Any]) -> tuple[bool, str]:
        from .competitor import check_all

        _, changes = check_all(settings)
        return (True, f"{len(changes)} تغيير") if changes else (True, "مفيش تغييرات")

    return {
        "scout": run_scout,
        "publish": run_publish,
        "inbox": inbox,
        "competitor": run_competitor,
    }


def drain_now(settings: Any) -> str:
    """بيفرّغ الطابور لو النت رجع. بيرجع رسالة تتحط في اللوج/الشات."""
    net = is_online(settings, force=True)
    queue = OfflineQueue(queue_path(settings))
    if not queue.count():
        return "الطابور فاضي."
    if not net.online:
        return f"لسه مفيش نت ({net.reason}). الطابور مستني {queue.count()} شغلة."
    finished, messages = queue.drain(default_handlers(settings))
    head = f"النت رجع: خلّصت {finished} شغلة من الطابور."
    return "\n".join([head, *messages]) if messages else head


def fire_offline_drain(db_path: str | None = None) -> bool:
    """بيتنفذ جوه المجدول كل شوية: لو النت رجع، ينفّذ اللي مستني."""
    from .config import load_settings

    settings = load_settings()
    queue = OfflineQueue(queue_path(settings))
    if not queue.count():
        return False
    if not is_online(settings, force=True).online:
        return False
    finished, _ = queue.drain(default_handlers(settings))
    return finished > 0
