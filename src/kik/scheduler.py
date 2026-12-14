"""مجددول الجوبات: APScheduler + مخزن في نفس ملف SQLite.

الجوب لما يضرب مابيكلمش تليجرام بنفسه. بيكتب سطر في صندوق الوارد،
والبوت هو اللي بياخده ويشغّل الوكيل عليه ويبعت الرد. كده الجوب شغال
حتى لو البوت كان مقفول وقت الضربة.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from .db import Database, new_id
from .config import Settings

JOB_FUNC = "kik.scheduler:fire_job"


def fire_job(job_id: str, db_path: str | None = None) -> None:
    """بتتنفذ جوه المجدول. لازم تفضل top-level عشان تتخزن في الـ job store."""
    from .config import load_settings

    path = Path(db_path) if db_path else load_settings().db_path
    db = Database(path)
    db.init()
    job = db.get_job(job_id)
    if not job or not int(job.get("enabled", 0)):
        return
    db.enqueue(job["chat_id"], job["prompt"], source=f"job:{job_id}")
    db.mark_fired(job_id)


PROMISE_JOB_ID = "kik-promise-chase"
REVIEW_JOB_ID = "kik-weekly-review"
SCOUT_JOB_ID = "kik-github-scout"
OFFLINE_JOB_ID = "offline-drain"
TIMETABLE_JOB_ID = "timetable-reminders"
BRIEF_JOB_ID = "morning-brief"
STUDY_JOB_ID = "study-loop"
COMPETITOR_JOB_ID = "competitor-watch"


def fire_promise_chase(db_path: str | None = None, self_dir: str | None = None) -> int:
    """بيتنفذ جوه المجدول: بيلاحق الوعود المستحقة."""
    from .config import load_settings
    from .promises import PromiseLedger
    from .self_model import SelfModel

    settings = load_settings()
    path = Path(db_path) if db_path else settings.db_path
    db = Database(path)
    db.init()
    self_model = SelfModel(Path(self_dir) if self_dir else settings.self_dir)
    return len(PromiseLedger(db, settings).chase(self_model))


def fire_weekly_review(db_path: str | None = None, chat_id: str = "") -> bool:
    """بيحط برومبت المراجعة الأسبوعية في صندوق الوارد، وكيك هو اللي بيكتبها."""
    from .config import load_settings

    settings = load_settings()
    path = Path(db_path) if db_path else settings.db_path
    db = Database(path)
    db.init()

    target = chat_id or (str(settings.owner_ids[0]) if settings.owner_ids else "")
    if not target:
        return False

    stats = db.promise_stats()
    turns = db.recent_turns(limit=200)
    failed = sum(1 for row in turns if not row.get("ok"))
    db.enqueue(
        target,
        (
            "وقت المراجعة الأسبوعية. راجع أسبوعك بصراحة: "
            "اللي اشتغل، اللي ماشتغلش، وتغيير واحد بس تعمله الأسبوع الجاي. "
            f"أرقامك: ردود {len(turns)} (فشل {failed})، "
            f"وعود مفتوحة {stats.get('open', 0)}، اتنفذت {stats.get('done', 0)}، "
            f"اتلغت {stats.get('dropped', 0)}. "
            "اكتب المراجعة بأداة save_weekly_review. ولو اتعلمت درس جديد من "
            "الشغل معاه الأسبوع ده (حاجة اتعملت غلط واتصلحت، أو حاجة عجبته)، "
            "ضيفه بأداة add_lesson بالشكل: الموقف / الدرس / أعمله إزاي."
        ),
        source="review",
    )
    return True


def jobstore_url(db_path: Path) -> str:
    return f"sqlite:///{Path(db_path).as_posix()}"


class JobScheduler:
    def __init__(self, settings: Settings, db: Database | None = None):
        self.settings = settings
        self.db = db or Database(settings.db_path)
        self._scheduler = BackgroundScheduler(
            timezone=settings.timezone,
            jobstores={"default": SQLAlchemyJobStore(url=jobstore_url(settings.db_path))},
            job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 3600},
        )
        self._started = False

    # ---------- دورة الحياة ----------
    def start(self) -> None:
        if not self._started:
            self.db.init()
            self._scheduler.start()
            self._started = True

    def shutdown(self, wait: bool = False) -> None:
        if self._started:
            self._scheduler.shutdown(wait=wait)
            self._started = False

    @property
    def running(self) -> bool:
        return self._started

    # ---------- إدارة ----------
    def add(
        self,
        name: str,
        prompt: str,
        chat_id: str,
        cron: str | None = None,
        every_minutes: int | None = None,
    ) -> dict[str, Any]:
        name = (name or "").strip() or "job"
        prompt = (prompt or "").strip()
        if not prompt:
            raise ValueError("الجوب لازم يكون فيه prompt: اللي الوكيل يعمله لما يضرب.")
        if not cron and not every_minutes:
            raise ValueError("حدد cron أو every_minutes.")

        if cron:
            trigger = CronTrigger.from_crontab(cron, timezone=self.settings.timezone)
            schedule = f"cron:{cron}"
        else:
            minutes = int(every_minutes or 0)
            if minutes < 1:
                raise ValueError("every_minutes لازم يكون 1 على الأقل.")
            trigger = IntervalTrigger(minutes=minutes, timezone=self.settings.timezone)
            schedule = f"every:{minutes}m"

        job_id = new_id("job")
        self.db.init()
        self.db.add_job(job_id, name, prompt, chat_id, schedule)
        self._scheduler.add_job(
            JOB_FUNC,
            trigger=trigger,
            id=job_id,
            name=name,
            args=[job_id, str(self.settings.db_path)],
            replace_existing=True,
        )
        return {
            "id": job_id,
            "name": name,
            "schedule": schedule,
            "next_run": self.next_run(job_id),
        }

    def list(self) -> list[dict[str, Any]]:
        """كل الجوبات: اللي انت عملتها + جوبات كيك الأساسية."""
        jobs = {job["id"]: dict(job) for job in self.db.list_jobs()}
        for scheduled in self._scheduler.get_jobs():
            entry = jobs.get(scheduled.id)
            if entry is None:
                entry = {
                    "id": scheduled.id,
                    "name": scheduled.name or scheduled.id,
                    "prompt": "",
                    "chat_id": "",
                    "schedule": str(scheduled.trigger),
                    "enabled": 1,
                    "created_at": "",
                    "last_fired_at": None,
                }
                jobs[scheduled.id] = entry
            entry["next_run"] = (
                scheduled.next_run_time.isoformat() if scheduled.next_run_time else None
            )
        return list(jobs.values())

    def next_run(self, job_id: str) -> str | None:
        job = self._scheduler.get_job(job_id)
        if job and job.next_run_time:
            return job.next_run_time.isoformat()
        return None

    def remove(self, job_id: str) -> bool:
        removed = False
        try:
            self._scheduler.remove_job(job_id)
            removed = True
        except Exception:  # noqa: BLE001 - ممكن يكون مش موجود في المجدول بس في الداتابيز
            pass
        disabled = self.db.disable_job(job_id)
        return removed or disabled

    def ensure_default_jobs(self) -> list[str]:
        """بيضيف جوبات الأساس: ملاحقة الوعود، المراجعة، وكشّاف المكتبات."""
        created: list[str] = []
        if self.settings.promise_chase_minutes and self.settings.promise_chase_minutes > 0:
            if self._scheduler.get_job(PROMISE_JOB_ID) is None:
                self._scheduler.add_job(
                    fire_promise_chase,
                    trigger=IntervalTrigger(
                        minutes=int(self.settings.promise_chase_minutes),
                        timezone=self.settings.timezone,
                    ),
                    id=PROMISE_JOB_ID,
                    name="ملاحقة الوعود",
                    args=[str(self.settings.db_path), str(self.settings.self_dir)],
                    replace_existing=True,
                )
                created.append(PROMISE_JOB_ID)

        cron = (self.settings.review_cron or "").strip()
        if cron and self._scheduler.get_job(REVIEW_JOB_ID) is None:
            try:
                trigger = CronTrigger.from_crontab(cron, timezone=self.settings.timezone)
            except ValueError:
                trigger = None
            if trigger is not None:
                chat_id = str(self.settings.owner_ids[0]) if self.settings.owner_ids else ""
                self._scheduler.add_job(
                    fire_weekly_review,
                    trigger=trigger,
                    id=REVIEW_JOB_ID,
                    name="المراجعة الأسبوعية",
                    args=[str(self.settings.db_path), chat_id],
                    replace_existing=True,
                )
                created.append(REVIEW_JOB_ID)

        scout_cron = (getattr(self.settings, "scout_cron", "") or "").strip()
        if scout_cron and self._scheduler.get_job(SCOUT_JOB_ID) is None:
            try:
                trigger = CronTrigger.from_crontab(scout_cron, timezone=self.settings.timezone)
            except ValueError:
                trigger = None
            if trigger is not None:
                from .scout import fire_scout

                self._scheduler.add_job(
                    fire_scout,
                    trigger=trigger,
                    id=SCOUT_JOB_ID,
                    name="كشّاف المكتبات (GitHub)",
                    args=[str(self.settings.db_path)],
                    replace_existing=True,
                )
                created.append(SCOUT_JOB_ID)
        brief_cron = (getattr(self.settings, "brief_cron", "") or "").strip()
        if brief_cron and self._scheduler.get_job(BRIEF_JOB_ID) is None:
            try:
                brief_trigger = CronTrigger.from_crontab(
                    brief_cron, timezone=self.settings.timezone
                )
            except ValueError:
                brief_trigger = None
            if brief_trigger is not None:
                from .brief import fire_brief

                self._scheduler.add_job(
                    fire_brief,
                    trigger=brief_trigger,
                    id=BRIEF_JOB_ID,
                    name="موجز الصبح",
                    args=[str(self.settings.db_path)],
                    replace_existing=True,
                )
                created.append(BRIEF_JOB_ID)

        study_cron = (getattr(self.settings, "study_cron", "") or "").strip()
        if study_cron and self._scheduler.get_job(STUDY_JOB_ID) is None:
            try:
                study_trigger = CronTrigger.from_crontab(
                    study_cron, timezone=self.settings.timezone
                )
            except ValueError:
                study_trigger = None
            if study_trigger is not None:
                from .study import fire_study

                self._scheduler.add_job(
                    fire_study,
                    trigger=study_trigger,
                    id=STUDY_JOB_ID,
                    name="حلقة المذاكرة",
                    args=[str(self.settings.db_path)],
                    replace_existing=True,
                )
                created.append(STUDY_JOB_ID)

        competitor_cron = (getattr(self.settings, "competitor_cron", "") or "").strip()
        if competitor_cron and self._scheduler.get_job(COMPETITOR_JOB_ID) is None:
            try:
                competitor_trigger = CronTrigger.from_crontab(
                    competitor_cron, timezone=self.settings.timezone
                )
            except ValueError:
                competitor_trigger = None
            if competitor_trigger is not None:
                from .competitor import fire_competitors

                self._scheduler.add_job(
                    fire_competitors,
                    trigger=competitor_trigger,
                    id=COMPETITOR_JOB_ID,
                    name="مراقبة المنافسين",
                    args=[str(self.settings.db_path)],
                    replace_existing=True,
                )
                created.append(COMPETITOR_JOB_ID)

        if self._scheduler.get_job(TIMETABLE_JOB_ID) is None:
            from .timetable import fire_timetable

            self._scheduler.add_job(
                fire_timetable,
                trigger=IntervalTrigger(minutes=5, timezone=self.settings.timezone),
                id=TIMETABLE_JOB_ID,
                name="تذكير المحاضرات",
                args=[str(self.settings.db_path)],
                replace_existing=True,
            )
            created.append(TIMETABLE_JOB_ID)

        if self._scheduler.get_job(OFFLINE_JOB_ID) is None:
            from .offline import fire_offline_drain

            self._scheduler.add_job(
                fire_offline_drain,
                trigger=IntervalTrigger(minutes=10, timezone=self.settings.timezone),
                id=OFFLINE_JOB_ID,
                name="تفريغ شغل الأوفلاين لما النت يرجع",
                args=[str(self.settings.db_path)],
                replace_existing=True,
            )
            created.append(OFFLINE_JOB_ID)
        return created

    def add_publish_job(self, item_id: str, when_dt, notice_minutes: int = 10) -> None:
        """بيسجل ضربة نشر في وقتها + تنبيه قبلها."""
        from datetime import datetime, timedelta

        from apscheduler.triggers.date import DateTrigger

        from .publisher import fire_publish, fire_publish_notice

        self._scheduler.add_job(
            fire_publish,
            trigger=DateTrigger(run_date=when_dt, timezone=self.settings.timezone),
            id=f"publish-{item_id}",
            name=f"نشر {item_id}",
            args=[item_id, str(self.settings.db_path)],
            replace_existing=True,
        )
        notice_at = when_dt - timedelta(minutes=notice_minutes)
        if notice_at > datetime.now(notice_at.tzinfo):
            self._scheduler.add_job(
                fire_publish_notice,
                trigger=DateTrigger(run_date=notice_at, timezone=self.settings.timezone),
                id=f"publish-notice-{item_id}",
                name=f"تنبيه نشر {item_id}",
                args=[item_id, str(self.settings.db_path)],
                replace_existing=True,
            )

    def tick_now(self, job_id: str) -> None:
        """تنفيذ فوري (للتجربة والاختبارات)."""
        fire_job(job_id, str(self.settings.db_path))


def describe_schedule(job: dict[str, Any]) -> str:
    schedule = job.get("schedule", "")
    if schedule.startswith("every:"):
        return f"كل {schedule.split(':', 1)[1]}"
    if schedule.startswith("cron:"):
        return f"cron {schedule.split(':', 1)[1]}"
    return schedule or "؟"


def format_jobs(jobs: list[dict[str, Any]]) -> str:
    if not jobs:
        return "مفيش جوبات متسجلة."
    lines = []
    for job in jobs:
        lines.append(
            "- {} | {} | {} | آخر ضربة: {}".format(
                job["id"],
                job["name"],
                describe_schedule(job),
                job.get("last_fired_at") or "لسه",
            )
        )
    return "\n".join(lines)
