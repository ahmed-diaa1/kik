"""مراقبة المنافسين: صفحة اتغيرت ولا لأ، وإيه اللي اتغير.

مفيش أسماء منافسين في الكود: القايمة بتتبني وقت التشغيل
(`data/competitors.json`). الفحص بيجيب الصفحة، يطلّع نصها، يقارنه بآخر نسخة،
ولو فيه فرق بيقول إيه اللي زاد وإيه اللي اتشال — مش بس "اتغيرت".

القواعد:
- أول فحص = خط أساس، مش تغيير. مفيش إشعار كاذب من أول مرة.
- من غير نت: الشغل بيتسجل في طابور الأوفلاين ويتنفّذ لما يرجع.
- الصفحة اللي مش بترجع أو فاضية = مش تغيير، وبتتقال صريحة في التقرير.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

MAX_CHARS = 20000
MAX_WATCHES = 25


@dataclass
class Watch:
    name: str
    url: str
    keywords: list[str]
    note: str = ""
    last_hash: str = ""
    last_text: str = ""
    checked_at: str = ""

    def label(self) -> str:
        return f"{self.name} ({self.url})"


def store_path(settings: Any) -> Path:
    return Path(getattr(settings, "data_dir", ".")) / "competitors.json"


def load(settings: Any) -> list[Watch]:
    path = store_path(settings)
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    watches: list[Watch] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or not item.get("url"):
            continue
        watches.append(
            Watch(
                name=str(item.get("name") or item["url"]),
                url=str(item["url"]),
                keywords=[str(word) for word in item.get("keywords", []) or []],
                note=str(item.get("note", "") or ""),
                last_hash=str(item.get("last_hash", "") or ""),
                last_text=str(item.get("last_text", "") or ""),
                checked_at=str(item.get("checked_at", "") or ""),
            )
        )
    return watches


def save(settings: Any, watches: list[Watch]) -> Path:
    path = store_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            [
                {
                    "name": watch.name,
                    "url": watch.url,
                    "keywords": watch.keywords,
                    "note": watch.note,
                    "last_hash": watch.last_hash,
                    "last_text": watch.last_text,
                    "checked_at": watch.checked_at,
                }
                for watch in watches[:MAX_WATCHES]
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return path


def add(
    settings: Any,
    url: str,
    name: str = "",
    keywords: str = "",
    note: str = "",
) -> tuple[bool, str]:
    clean = (url or "").strip()
    if not clean.startswith(("http://", "https://")):
        return False, "اللينك لازم يبدأ بـhttp:// أو https://"
    watches = load(settings)
    if any(watch.url == clean for watch in watches):
        return False, "الصفحة دي متضافة بالفعل."
    if len(watches) >= MAX_WATCHES:
        return False, f"الحد {MAX_WATCHES} صفحة. شيل واحدة الأول."
    words = [part.strip() for part in re.split(r"[,،]", keywords or "") if part.strip()]
    watches.append(Watch(name=name or clean, url=clean, keywords=words, note=note))
    save(settings, watches)
    return True, f"بقيت بتراقب: {name or clean}"


def remove(settings: Any, name_or_url: str) -> tuple[bool, str]:
    wanted = (name_or_url or "").strip().lower()
    watches = load(settings)
    kept = [
        watch
        for watch in watches
        if watch.url.lower() != wanted and watch.name.lower() != wanted
    ]
    if len(kept) == len(watches):
        return False, "مفيش صفحة بالاسم ده."
    save(settings, kept)
    return True, "اتشالت من المراقبة."


def format_watches(settings: Any) -> str:
    watches = load(settings)
    if not watches:
        return "مفيش صفحات بتراقبها. ضيف واحدة: competitor add <لينك> <اسم>"
    lines = [f"بتراقب {len(watches)} صفحة:"]
    for watch in watches:
        checked = f" | آخر فحص: {watch.checked_at[:16]}" if watch.checked_at else " | لسه مافحشتهاش"
        keywords = f" | كلمات: {', '.join(watch.keywords)}" if watch.keywords else ""
        lines.append(f"- {watch.name}: {watch.url}{keywords}{checked}")
    return "\n".join(lines)


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def fingerprint(text: str) -> str:
    return hashlib.sha1(normalize(text).encode("utf-8")).hexdigest()


def diff_summary(old: str, new: str, limit: int = 8) -> str:
    """إيه اللي زاد وإيه اللي اتشال، في سطور قليلة."""
    old_lines = [line.strip() for line in (old or "").splitlines() if line.strip()]
    new_lines = [line.strip() for line in (new or "").splitlines() if line.strip()]
    added: list[str] = []
    removed: list[str] = []
    for line in difflib.unified_diff(old_lines, new_lines, lineterm="", n=0):
        if line.startswith("+") and not line.startswith("+++"):
            added.append(line[1:].strip())
        elif line.startswith("-") and not line.startswith("---"):
            removed.append(line[1:].strip())
    bits: list[str] = []
    if added:
        bits.append("جديد: " + " / ".join(added[:limit]))
    if removed:
        bits.append("اتشال: " + " / ".join(removed[:limit]))
    if not bits:
        return "النص اتغير بس الفرق مش في السطور (تغيير بسيط)."
    return "\n".join(bits)


def _default_fetch(url: str) -> str:
    from .tools.web import _http_get, html_to_text

    response = _http_get(url)
    raw = response.text if hasattr(response, "text") else ""
    if "html" in (response.headers.get("content-type", "").lower()) or "<html" in raw[:400].lower():
        raw = html_to_text(raw)
    return raw[:MAX_CHARS]


def check_all(
    settings: Any,
    fetch: Callable[[str], str] | None = None,
    online: bool | None = None,
) -> tuple[str, list[str]]:
    """بيفحص كل الصفحات. بيرجع (تقرير، رسايل تغييرات)."""
    watches = load(settings)
    if not watches:
        return format_watches(settings), []
    if online is None:
        from .offline import is_online

        online = is_online(settings).online
    if not online:
        from .offline import defer

        defer(settings, "competitor", {}, "فحص المنافسين كان مستني النت")
        return "مفيش نت دلوقتي، فحص المنافسين اتسجل في الطابور.", []

    getter = fetch or _default_fetch
    changes: list[str] = []
    notes: list[str] = []
    for watch in watches:
        try:
            text = getter(watch.url)
        except Exception as exc:  # noqa: BLE001
            notes.append(f"- {watch.name}: الفحص فشل ({type(exc).__name__})")
            continue
        if not normalize(text):
            notes.append(f"- {watch.name}: الصفحة رجعت فاضية، مش هعتبرها تغيير")
            continue
        current = fingerprint(text)
        if not watch.last_hash:
            watch.last_hash = current
            watch.last_text = text
            watch.checked_at = _now()
            notes.append(f"- {watch.name}: خط أساس اتسجل (أول فحص).")
            continue
        if current != watch.last_hash:
            summary = diff_summary(watch.last_text, text)
            changes.append(f"{watch.name}: {watch.url}\n{summary}")
            watch.last_hash = current
            watch.last_text = text
        watch.checked_at = _now()
    save(settings, watches)

    report = ["فحص المنافسين:"]
    if changes:
        report.append(f"فيه {len(changes)} صفحة اتغيرت:")
        report.extend(changes)
    else:
        report.append("مفيش تغييرات.")
    if notes:
        report.extend(notes)
    return "\n".join(report), changes


def fire_competitors(db_path: str | None = None) -> bool:
    """بيتنفذ جوه المجدول: يفحص ويبعت بس لو فيه تغيير."""
    from .config import load_settings
    from .db import Database

    settings = load_settings()
    report, changes = check_all(settings)
    if not changes:
        return False
    target = str(settings.owner_ids[0]) if settings.owner_ids else ""
    if not target:
        return False
    db = Database(Path(db_path) if db_path else settings.db_path)
    db.init()
    db.enqueue(
        target,
        "بلّغ صاحبك بتغييرات صفحات المنافسين دي في نقاط قصيرة، من غير زيادة:\n" + report,
        source="competitor",
    )
    return True


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")
