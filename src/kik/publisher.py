"""النشر المجدول على منصة الكورس: طابور دائم، إعادة محاولة، ولوج واضح.

الفكرة: صاحب اللابتوب يدّي كيك الملفات والهدف والوقت، وكيك بينشر في الوقت
المحدد بالظبط. اللي مبيحصلش في وقته بيتقال، مش بيتنسي:

- **مخزن دائم**: `data/publishes.json` + `data/publish_targets.json`. الجدولة
  بتتعاد على المجدول أول ما البوت يقوم، فالنشر المستني بيعيش بعد إعادة التشغيل.
- **ضاعت الضربة؟** أي عنصر وقته عدّى وهو لسه في الطابور بيتعلّم `missed`
  وبيوصل تنبيه، بدل ما يختفي.
- **إعادة محاولة**: 3 محاولات بفاصل متزايد (5s, 20s, 60s). لو كلهم فشلوا،
  الحالة `failed` والسبب بيتكتب وبيتبعت تنبيه.
- **موافقة أول مرة لكل هدف**: أي هدف جديد بيتسجل `pending` لحد `/confirm`.
  بعد كده النشر عليه بيمشي من غير سؤال، إلا لو صاحب اللابتوب رجّعه.
- **تنبيه قبل الضربة**: رسالة في صندوق الوارد قبل الوقت بـ 10 دقايق.

الرفع نفسه واجهة (`Uploader`): `FolderUploader` بينسخ لمجلد (منصة محلية أو
مجلد متزامن)، و`StubUploader` للتجربة. توصيل منصة معينة = كلاس جديد بنفس
الواجهة، والـ hook موثّق هنا وفي README.
"""
from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from .config import Settings
from .db import new_id

RETRY_DELAYS = (5, 20, 60)
NOTICE_BEFORE_MINUTES = 10
STATUSES = ("waiting_approval", "queued", "sent", "failed", "missed", "cancelled")


def _now() -> datetime:
    return datetime.now()


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def _parse(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat((value or "").replace("Z", "+00:00"))
    except ValueError:
        return None


@dataclass
class PublishItem:
    id: str
    target: str
    when: str
    files: list[str] = field(default_factory=list)
    course: str = ""
    status: str = "queued"
    attempts: int = 0
    last_error: str = ""
    created_at: str = ""
    sent_at: str = ""

    @property
    def when_dt(self) -> datetime | None:
        return _parse(self.when)

    def describe(self) -> str:
        files = ", ".join(Path(name).name for name in self.files) or "مفيش ملفات"
        return (
            f"{self.id} | {self.when} | {self.target}"
            f"{(' / ' + self.course) if self.course else ''} | {files} | {self.status}"
        )


class PublishStore:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.items_path = Path(settings.data_dir) / "publishes.json"
        self.targets_path = Path(settings.data_dir) / "publish_targets.json"
        self.log_path = Path(settings.data_dir) / "publishes-log.jsonl"

    # ---------- التخزين ----------
    def load(self) -> list[PublishItem]:
        if not self.items_path.exists():
            return []
        try:
            rows = json.loads(self.items_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return []
        items: list[PublishItem] = []
        for row in rows:
            try:
                items.append(PublishItem(**row))
            except TypeError:
                continue
        return items

    def save(self, items: list[PublishItem]) -> None:
        self.items_path.parent.mkdir(parents=True, exist_ok=True)
        self.items_path.write_text(
            json.dumps([asdict(item) for item in items], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def get(self, item_id: str) -> PublishItem | None:
        return next((item for item in self.load() if item.id == item_id), None)

    def update(self, item: PublishItem) -> None:
        items = [row for row in self.load() if row.id != item.id]
        items.append(item)
        items.sort(key=lambda row: row.when)
        self.save(items)

    # ---------- الأهداف ----------
    def targets(self) -> dict[str, dict[str, Any]]:
        if not self.targets_path.exists():
            return {}
        try:
            return json.loads(self.targets_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    def target_state(self, name: str) -> dict[str, Any]:
        return self.targets().get(name, {"approved": False})

    def approve_target(self, name: str, folder: str = "") -> None:
        data = self.targets()
        data[name] = {"approved": True, "folder": folder}
        self.targets_path.parent.mkdir(parents=True, exist_ok=True)
        self.targets_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    # ---------- اللوج ----------
    def log(self, item: PublishItem, action: str, detail: str = "") -> None:
        row = {
            "ts": _iso(_now()),
            "id": item.id,
            "target": item.target,
            "course": item.course,
            "files": [Path(name).name for name in item.files],
            "action": action,
            "detail": detail[:300],
        }
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    def recent_log(self, limit: int = 10) -> list[dict[str, Any]]:
        if not self.log_path.exists():
            return []
        rows: list[dict[str, Any]] = []
        for line in self.log_path.read_text(encoding="utf-8").splitlines()[-limit:]:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return rows


class Uploader:
    """الواجهة اللي أي منصة نشر بتحتاجها."""

    def upload(self, item: PublishItem, folder: Path) -> tuple[bool, str]:
        raise NotImplementedError


class FolderUploader(Uploader):
    """بينسخ الملفات لمجلد الهدف (منصة محلية أو مجلد متزامن مع السحابة)."""

    def __init__(self, folder: str = ""):
        self.folder = folder

    def upload(self, item: PublishItem, folder: Path) -> tuple[bool, str]:
        target = Path(self.folder or folder)
        if not str(target).strip():
            return False, "مفيش مجلد هدف متظبط."
        try:
            target.mkdir(parents=True, exist_ok=True)
            copied = []
            for name in item.files:
                source = Path(name)
                if not source.exists():
                    return False, f"مفيش ملف بالمسار ده: {source}"
                shutil.copy2(source, target / source.name)
                copied.append(source.name)
        except OSError as exc:
            return False, f"النسخ فشل: {exc}"
        return True, f"اتنشر {len(copied)} ملف في {target}"


class StubUploader(Uploader):
    """للاختبارات: بيفشل عدد مرات معين وبعدين بينجح."""

    def __init__(self, fail_times: int = 0):
        self.fail_times = fail_times
        self.calls: list[str] = []

    def upload(self, item: PublishItem, folder: Path) -> tuple[bool, str]:
        self.calls.append(item.id)
        if len(self.calls) <= self.fail_times:
            return False, f"المنصة رفضت (محاولة {len(self.calls)})"
        return True, "اتنشر (وهمي)"


def fire_publish(item_id: str, db_path: str | None = None) -> bool:
    """بيتنفذ جوه المجدول: ينشر العنصر ويبلّغ بالنتيجة في صندوق الوارد."""
    from .config import load_settings
    from .db import Database

    settings = load_settings()
    db = Database(Path(db_path) if db_path else settings.db_path)
    db.init()
    from .offline import defer_if_offline

    if defer_if_offline(
        settings, "publish", {"item_id": item_id}, f"نشر {item_id} كان مستني النت"
    ):
        return False

    publisher = Publisher(settings)
    ok, message = publisher.fire(item_id)
    item = publisher.store.get(item_id)
    target = str(settings.owner_ids[0]) if settings.owner_ids else ""
    if target and item is not None:
        db.enqueue(
            target,
            (
                ("النشر نجح. " if ok else "النشر فشل. ")
                + f"العنصر {item.id} على {item.target}"
                + (f" / {item.course}" if item.course else "")
                + f" وقت {item.when}. التفاصيل: {message}\n"
                "بلّغ صاحبك بسطرين: اتنشر ولا لأ، فين، وإيه سبب الفشل لو فشل."
            ),
            source="publish",
        )
    return ok


def fire_publish_notice(item_id: str, db_path: str | None = None) -> bool:
    """تنبيه قبل الضربة: بيحط رسالة في صندوق الوارد."""
    from .config import load_settings
    from .db import Database

    settings = load_settings()
    db = Database(Path(db_path) if db_path else settings.db_path)
    db.init()
    item = PublishStore(settings).get(item_id)
    target = str(settings.owner_ids[0]) if settings.owner_ids else ""
    if item is None or not target:
        return False
    db.enqueue(
        target,
        (
            f"النشر {item.id} على {item.target} بعد شوية (ميعاده {item.when}). "
            "الملفات: " + ", ".join(Path(name).name for name in item.files) + ". "
            "لو عايز تلغيه: /cancel " + item.id
        ),
        source="publish-notice",
    )
    return True


class Publisher:
    def __init__(self, settings: Settings, uploader: Uploader | None = None, sleep: Callable[[float], None] | None = None):
        self.settings = settings
        self.store = PublishStore(settings)
        self.uploader = uploader or FolderUploader("")
        self.sleep = sleep or (lambda seconds: __import__("time").sleep(seconds))

    # ---------- إضافة ----------
    def add(
        self,
        target: str,
        files: list[str],
        when: str,
        course: str = "",
    ) -> tuple[bool, str]:
        moment = _parse(when)
        if moment is None:
            return False, "الوقت مش مفهوم. استخدم صيغة 2026-12-20T09:00."
        if not (target or "").strip():
            return False, "حدد الهدف (اسم المنصة/الكورس)."
        if not files:
            return False, "مفيش ملفات."
        missing = [name for name in files if not Path(name).exists()]
        if missing:
            return False, "مفيش ملفات بالمسارات دي: " + ", ".join(missing)

        approved = bool(self.store.target_state(target).get("approved"))
        item = PublishItem(
            id=new_id("pub"),
            target=target.strip(),
            when=_iso(moment),
            files=list(files),
            course=course.strip(),
            status="queued" if approved else "waiting_approval",
            created_at=_iso(_now()),
        )
        items = self.store.load()
        items.append(item)
        items.sort(key=lambda row: row.when)
        self.store.save(items)
        self.store.log(item, "queued", item.status)

        if not approved:
            return True, (
                f"اتسجل {item.id} بس مستني موافقة: الهدف \"{target}\" أول مرة. "
                f"لو موافق اكتب: /confirm {item.id}"
            )
        return True, f"اتسجل {item.id} هينشر {item.when} على {target}."

    def add_week(self, rows: list[dict[str, Any]]) -> tuple[bool, str]:
        """جدول أسبوع كامل مرة واحدة. كل صف: target/files/when/course."""
        if not rows:
            return False, "مفيش صفوف في الجدول."
        added: list[str] = []
        problems: list[str] = []
        for row in rows:
            ok, message = self.add(
                str(row.get("target", "")),
                [str(name) for name in (row.get("files") or [])],
                str(row.get("when", "")),
                str(row.get("course", "")),
            )
            if ok:
                added.append(message)
            else:
                problems.append(message)
        if not added:
            return False, "\n".join(problems)
        summary = f"اتسجل {len(added)} عنصر."
        if problems:
            summary += "\nماحصلش:\n" + "\n".join(f"- {item}" for item in problems)
        return True, summary + "\n" + "\n".join(added[:10])

    def approve(self, item_id: str, folder: str = "") -> tuple[bool, str]:
        """موافقة على هدف أول مرة: بيوافق على الهدف ويحوّل العنصر لطابور."""
        item = self.store.get(item_id)
        if item is None:
            return False, f"مفيش عنصر بالرقم {item_id}."
        self.store.approve_target(item.target, folder)
        item.status = "queued"
        self.store.update(item)
        self.store.log(item, "approved", item.target)
        return True, f"الهدف \"{item.target}\" اتوافق عليه. {item.id} بقى في الطابور."

    def cancel(self, item_id: str) -> tuple[bool, str]:
        item = self.store.get(item_id)
        if item is None:
            return False, f"مفيش عنصر بالرقم {item_id}."
        if item.status in {"sent", "cancelled"}:
            return False, f"العنصر حالته {item.status} خلاص."
        item.status = "cancelled"
        self.store.update(item)
        self.store.log(item, "cancelled")
        return True, f"اتلغى: {item.id}"

    def edit(self, item_id: str, when: str = "", course: str = "") -> tuple[bool, str]:
        item = self.store.get(item_id)
        if item is None:
            return False, f"مفيش عنصر بالرقم {item_id}."
        if item.status == "sent":
            return False, "العنصر اتنشر خلاص، مفيش تعديل."
        if when:
            moment = _parse(when)
            if moment is None:
                return False, "الوقت الجديد مش مفهوم."
            item.when = _iso(moment)
        if course:
            item.course = course
        self.store.update(item)
        self.store.log(item, "edited", item.when)
        return True, f"اتعدل: {item.describe()}"

    # ---------- التنفيذ ----------
    def due(self, now: datetime | None = None) -> list[PublishItem]:
        moment = now or _now()
        return [
            item
            for item in self.store.load()
            if item.status == "queued" and item.when_dt is not None and item.when_dt <= moment
        ]

    def upcoming(self, within_minutes: int = NOTICE_BEFORE_MINUTES, now: datetime | None = None) -> list[PublishItem]:
        moment = now or _now()
        horizon = moment + timedelta(minutes=within_minutes)
        return [
            item
            for item in self.store.load()
            if item.status == "queued"
            and item.when_dt is not None
            and moment <= item.when_dt <= horizon
        ]

    def missed(self, now: datetime | None = None) -> list[PublishItem]:
        moment = now or _now()
        return [
            item
            for item in self.store.load()
            if item.status == "queued"
            and item.when_dt is not None
            and item.when_dt < moment - timedelta(minutes=2)
        ]

    def fire(self, item_id: str) -> tuple[bool, str]:
        """بينفّذ النشر: 3 محاولات بفاصل متزايد، وبيسجل كل حاجة."""
        item = self.store.get(item_id)
        if item is None:
            return False, f"مفيش عنصر بالرقم {item_id}."
        if item.status == "waiting_approval":
            return False, "العنصر لسه مستني موافقة على الهدف."
        if item.status != "queued":
            return False, f"العنصر حالته {item.status}، مفيش نشر."

        folder = Path(self.store.target_state(item.target).get("folder") or "")
        last_error = ""
        for attempt in range(1, len(RETRY_DELAYS) + 1):
            item.attempts = attempt
            ok, message = self.uploader.upload(item, folder)
            if ok:
                item.status = "sent"
                item.sent_at = _iso(_now())
                item.last_error = ""
                self.store.update(item)
                self.store.log(item, "sent", message)
                return True, f"اتنشر: {item.id} على {item.target}. {message}"
            last_error = message
            item.last_error = message
            self.store.update(item)
            self.store.log(item, f"attempt {attempt} failed", message)
            if attempt < len(RETRY_DELAYS):
                self.sleep(RETRY_DELAYS[attempt - 1])

        item.status = "failed"
        self.store.update(item)
        self.store.log(item, "failed", last_error)
        return False, f"فشل النشر بعد {item.attempts} محاولات: {last_error}"

    def check_missed(self, now: datetime | None = None) -> list[PublishItem]:
        """بيعلّم اللي وقته عدّى من غير ما يتنفذ، وبيرجعه للتنبيه."""
        late = self.missed(now)
        for item in late:
            item.status = "missed"
            item.last_error = "الوقت عدّى والبوت كان مقفول أو مشغول"
            self.store.update(item)
            self.store.log(item, "missed", item.when)
        return late

    def resume(self, scheduler=None) -> list[str]:
        """بيرجّع الجدولة بعد إعادة التشغيل. بيرجع اللي اتجدول."""
        scheduled: list[str] = []
        for item in self.store.load():
            if item.status != "queued" or item.when_dt is None:
                continue
            if scheduler is not None:
                scheduler.add_publish_job(item.id, item.when_dt)
            scheduled.append(item.id)
        return scheduled

    def pending_approvals(self) -> list[PublishItem]:
        return [item for item in self.store.load() if item.status == "waiting_approval"]

    def format_queue(self, limit: int = 20) -> str:
        items = [item for item in self.store.load() if item.status in {"queued", "waiting_approval"}]
        if not items:
            return "مفيش حاجة في طابور النشر."
        lines = [item.describe() for item in items[:limit]]
        waiting = self.pending_approvals()
        if waiting:
            lines.append("")
            lines.append("مستني موافقة على هدف أول مرة: " + ", ".join(row.id for row in waiting))
        return "\n".join(lines)
