"""ذاكرة الحياة وذاكرة الشغل: ملفات على الديسك، منفصلة، وبتتصحح.

- `data/memory/life/` : الناس، المشاكل، المواعيد اللي تهمه، التفاصيل الصغيرة.
- `data/memory/tasks/`: شغل جاري، قرارات، وعود.

كل إدخال ملف Markdown فيه frontmatter (id, kind, date, source, superseded_by).
التصحيح بيثبت: "ده غلط" بيعلّم الإدخال `superseded_by` وبيشيله من الاسترجاع،
ومابيتغطاش بإدخال جديد تحته. "انسى ده" بيشيله من الفهرس (والملف بيتنقل لـ
`_forgotten/` بدل الحذف النهائي، عشان يبقى فيه أثر لو رجع).

الاسترجاع بالصلة: كلمات + مرادفات، وحد أقصى للمقاطع، وكل نتيجة معاها
الملف اللي جت منه. لو مفيش حاجة: "مش فاكر" — مفيش تخمين.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .config import Settings

KINDS = ("life", "tasks")
SYNONYMS: dict[str, tuple[str, ...]] = {
    "امتحان": ("اختبار", "exam", "quiz", "final"),
    "مشكلة": ("مشاكل", "عطل", "problem", "issue", "مضايق"),
    "شغل": ("work", "job", "project", "مشروع", "مهمة"),
    "مذاكرة": ("study", "محاضرة", "lecture", "كورس", "course"),
    "فلوس": ("مصروف", "ميزانية", "budget", "money", "تكلفة"),
    "مزرعة": ("فراخ", "كتاكيت", "دواجن", "farm", "poultry"),
    "صاحب": ("صاحبي", "friend", "زميلي", "صديق"),
    "وعد": ("promise", "وعدته", "التزام"),
}
STOPWORDS = {"عن", "في", "من", "على", "ايه", "إيه", "كان", "كانت", "the", "a", "about", "what"}


def _norm(word: str) -> str:
    body = (word or "").lower()
    for source, target in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه")):
        body = body.replace(source, target)
    if body.startswith("ال") and len(body) > 3:
        body = body[2:]
    return body


def _tokens(text: str) -> list[str]:
    words = [_norm(word) for word in re.findall(r"[\w\u0600-\u06ff]+", (text or "").lower())]
    return [word for word in words if word and word not in {_norm(s) for s in STOPWORDS} and len(word) > 1]


def expand(query: str) -> set[str]:
    words = set(_tokens(query))
    for word in list(words):
        for key, values in SYNONYMS.items():
            normalized = {_norm(key), *(_norm(value) for value in values)}
            if word in normalized:
                words |= normalized
    return words


@dataclass
class Entry:
    id: str
    kind: str
    text: str
    date: str
    source: str = ""
    people: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    superseded_by: str = ""
    superseded_reason: str = ""

    @property
    def active(self) -> bool:
        return not self.superseded_by


def memory_root(settings: Settings) -> Path:
    return Path(settings.memory_dir)


def kind_dir(settings: Settings, kind: str) -> Path:
    folder = memory_root(settings) / kind
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _slug(text: str, limit: int = 40) -> str:
    body = re.sub(r"[^\w\u0600-\u06ff -]", "", (text or "").strip())[:limit].strip()
    return body.replace(" ", "-") or "entry"


class LifeMemory:
    """الذاكرتين: حياة وشغل، في نفس الواجهة.

    الاسترجاع هجين: FTS5 + embeddings (لو fastembed موجود)، ومعاه الطريقة
    القديمة (كلمات + مرادفات) كـ fallback ومكمّل.
    """

    def __init__(self, settings: Settings, embedder=None):
        self.settings = settings
        self._embedder = embedder
        self._index = None

    @property
    def index(self):
        if self._index is None:
            from .embeddings import HybridIndex

            self._index = HybridIndex(
                memory_root(self.settings) / "index.sqlite", embedder=self._embedder
            )
        return self._index

    # ---------- كتابة ----------
    def _path_for(self, kind: str, entry_id: str) -> Path:
        return kind_dir(self.settings, kind) / f"{entry_id}.md"

    def add(
        self,
        kind: str,
        text: str,
        source: str = "",
        people: list[str] | None = None,
        tags: list[str] | None = None,
        when: str = "",
    ) -> tuple[bool, str]:
        if kind not in KINDS:
            return False, f"نوع ذاكرة مش معروف: {kind}. المتاح: life / tasks."
        body = (text or "").strip()
        if len(body) < 3:
            return False, "الكلام قصير أوي. اكتب اللي عايز أفتكره."

        stamp = when or date.today().isoformat()
        entry_id = f"{kind}-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{abs(hash(body)) % 1000:03d}"
        entry = Entry(
            id=entry_id,
            kind=kind,
            text=body,
            date=stamp,
            source=source,
            people=people or [],
            tags=tags or [],
        )
        path = self._path_for(kind, entry_id)
        path.write_text(self._render(entry), encoding="utf-8")
        try:
            self.index.upsert(entry_id, kind, body, stamp)
        except Exception:  # noqa: BLE001 - الفهرس مكمل، مش أساسي
            pass
        return True, f"اتحفظت في ذاكرة {'الحياة' if kind == 'life' else 'الشغل'}: {entry_id}"

    def _render(self, entry: Entry) -> str:
        meta = asdict(entry)
        meta.pop("text")
        return "---\n" + json.dumps(meta, ensure_ascii=False) + "\n---\n\n" + entry.text + "\n"

    # ---------- قراءة ----------
    def _parse(self, path: Path) -> Entry | None:
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            return None
        if not raw.startswith("---"):
            return None
        parts = raw.split("---", 2)
        if len(parts) < 3:
            return None
        try:
            meta = json.loads(parts[1])
        except json.JSONDecodeError:
            return None
        text = parts[2].strip()
        return Entry(text=text, **meta)

    def all(self, kind: str | None = None, include_superseded: bool = False) -> list[Entry]:
        kinds = [kind] if kind in KINDS else list(KINDS)
        entries: list[Entry] = []
        for name in kinds:
            for path in sorted(kind_dir(self.settings, name).glob("*.md")):
                entry = self._parse(path)
                if entry is None:
                    continue
                if not include_superseded and not entry.active:
                    continue
                entries.append(entry)
        entries.sort(key=lambda item: item.date, reverse=True)
        return entries

    def get(self, entry_id: str) -> Entry | None:
        for kind in KINDS:
            path = self._path_for(kind, entry_id)
            if path.exists():
                return self._parse(path)
        return None

    def _write(self, entry: Entry) -> None:
        self._path_for(entry.kind, entry.id).write_text(self._render(entry), encoding="utf-8")

    # ---------- تصحيح وإنساء ----------
    def correct(self, entry_id: str, corrected_text: str = "", reason: str = "") -> tuple[bool, str]:
        """الإدخال الغلط بيتعلم superseded، ومابيرجعش في الاسترجاع."""
        entry = self.get(entry_id)
        if entry is None:
            return False, f"مفيش إدخال بالرقم {entry_id}."
        if corrected_text.strip():
            ok, message = self.add(
                entry.kind,
                corrected_text,
                source=f"تصحيح لـ {entry.id}",
                people=entry.people,
                tags=entry.tags,
            )
            if not ok:
                return False, message
            new_id = message.rsplit(":", 1)[-1].strip()
        else:
            new_id = ""
        entry.superseded_by = new_id or "محذوف"
        entry.superseded_reason = reason or "تصحيح من صاحبه"
        self._write(entry)
        return True, f"الإدخال {entry_id} اتعلّم إنه غلط ومش هيرجع في الاسترجاع."

    def forget(self, entry_id: str) -> tuple[bool, str]:
        entry = self.get(entry_id)
        if entry is None:
            return False, f"مفيش إدخال بالرقم {entry_id}."
        path = self._path_for(entry.kind, entry.id)
        try:
            from .undo import record_memory_forget

            record_memory_forget(self.settings, entry)
        except Exception:  # noqa: BLE001 - السجل مايوقفش المسح
            pass
        graveyard = memory_root(self.settings) / "_forgotten"
        graveyard.mkdir(parents=True, exist_ok=True)
        try:
            path.rename(graveyard / path.name)
            self.index.remove(entry.id)
        except OSError as exc:
            return False, f"مش قادر أشيله: {exc}"
        return True, f"اتشال من الذاكرة: {entry_id}"

    # ---------- استرجاع ----------
    def recall(self, query: str, kind: str | None = None, limit: int = 5) -> tuple[bool, list[Entry]]:
        """هجين: FTS5 + embeddings، وبعدها كلمات/مرادفات كمكمّل."""
        if not (query or "").strip():
            return False, []

        by_id = {entry.id: entry for entry in self.all(kind=kind)}
        ordered: list[Entry] = []
        try:
            for hit in self.index.search(query, limit=limit * 2):
                entry = by_id.get(hit.entry_id)
                if entry is not None and entry not in ordered:
                    ordered.append(entry)
        except Exception:  # noqa: BLE001 - أي مشكلة في الفهرس = الطريقة القديمة
            ordered = []

        if len(ordered) < limit:
            for entry in self._keyword_recall(query, kind, limit * 2):
                if entry not in ordered:
                    ordered.append(entry)
        return True, ordered[:limit]

    def _keyword_recall(self, query: str, kind: str | None, limit: int) -> list[Entry]:
        """الطريقة القديمة: كلمات + مرادفات مكتوبة."""
        words = expand(query)
        if not words:
            return []
        scored: list[tuple[float, Entry]] = []
        for entry in self.all(kind=kind):
            body = _tokens(entry.text + " " + " ".join(entry.people) + " " + " ".join(entry.tags))
            if not body:
                continue
            hits = len(words & set(body))
            if not hits:
                continue
            score = hits / (len(body) ** 0.5 or 1)
            if any(_norm(person) in words for person in entry.people):
                score += 0.5
            scored.append((score, entry))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [entry for _, entry in scored[:limit]]

    def format(self, entries: list[Entry], query: str = "") -> str:
        if not entries:
            return (
                f"مش فاكر حاجة عن \"{query}\". مفيش إدخال في الذاكرة بخصوص ده، "
                "ومش هخمّن."
            )
        lines = []
        for entry in entries:
            label = "حياة" if entry.kind == "life" else "شغل"
            source = f" | مصدر: {entry.source}" if entry.source else ""
            lines.append(f"- [{label} · {entry.date}] {entry.text}{source}\n  (الملف: {entry.kind}/{entry.id})")
        return "\n".join(lines)

    # ---------- المتصفح ----------
    def rebuild_index(self) -> tuple[bool, str]:
        """يعيد بناء فهرس البحث من الملفات (بعد نسخ أو تعديل يدوي)."""
        entries = self.all(include_superseded=True)
        count = 0
        for entry in entries:
            self.index.upsert(entry.id, entry.kind, entry.text, entry.date)
            count += 1
        stats = self.index.stats()
        return True, (
            f"الفهرس اتبنى من {count} إدخال. متجهات: {stats['vectors']} | "
            f"محرك: {stats['embedder']}"
        )

    def browser(self, kind: str | None = None) -> str:
        entries = self.all(kind=kind, include_superseded=True)
        if not entries:
            return "الذاكرة فاضية لسه."
        lines = [f"ذاكرة {'الحياة' if kind == 'life' else 'الشغل' if kind == 'tasks' else 'الحياة والشغل'}: {len(entries)} إدخال"]
        for entry in entries:
            mark = "" if entry.active else f" (متلغي ← {entry.superseded_by or 'محذوف'})"
            lines.append(f"- [{entry.kind} · {entry.date}] {entry.id}: {entry.text[:90]}{mark}")
        lines.append("")
        lines.append("تحذف/تصحح: `memory_forget` أو `memory_correct` برقم الإدخال.")
        return "\n".join(lines)

    def prompt_block(self, query: str = "", limit: int = 6) -> str:
        """اللي بيتحط في البرومبت: المقاطع الصلة بس، مش الملف كله."""
        entries = self.all()
        if not entries:
            return "(الذاكرة فاضية لسه)"
        if query:
            ok, relevant = self.recall(query, limit=limit)
            if ok and relevant:
                entries = relevant
            else:
                entries = entries[:3]
        else:
            entries = entries[:limit]
        lines = []
        for entry in entries:
            label = "حياة" if entry.kind == "life" else "شغل"
            lines.append(f"- ({label} · {entry.date}) {entry.text[:200]}")
        return "\n".join(lines)
