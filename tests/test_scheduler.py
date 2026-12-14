from __future__ import annotations

import pytest

from kik.db import Database
from kik.scheduler import JobScheduler


def _scheduler(settings):
    scheduler = JobScheduler(settings)
    scheduler.start()
    return scheduler


def test_add_and_list(settings):
    scheduler = _scheduler(settings)
    try:
        job = scheduler.add("تذكير", "قول لي أشرب مية", "123", every_minutes=15)
        assert job["id"].startswith("job-")
        assert job["next_run"]
        jobs = scheduler.list()
        assert len(jobs) == 1 and jobs[0]["name"] == "تذكير"
    finally:
        scheduler.shutdown()


def test_cron_job(settings):
    scheduler = _scheduler(settings)
    try:
        job = scheduler.add("صباح", "ملخص الصبح", "123", cron="0 9 * * *")
        assert job["schedule"] == "cron:0 9 * * *"
    finally:
        scheduler.shutdown()


def test_requires_schedule(settings):
    scheduler = _scheduler(settings)
    try:
        with pytest.raises(ValueError):
            scheduler.add("بدون", "مفيش وقت", "123")
        with pytest.raises(ValueError):
            scheduler.add("فاضي", "   ", "123", every_minutes=5)
    finally:
        scheduler.shutdown()


def test_jobs_persist_in_sqlite(settings):
    first = _scheduler(settings)
    try:
        job = first.add("دايم", "اسألني عن الشغل", "123", every_minutes=60)
    finally:
        first.shutdown()

    second = _scheduler(settings)
    try:
        ids = [row["id"] for row in second.list()]
        assert job["id"] in ids
        assert second.next_run(job["id"])
    finally:
        second.shutdown()


def test_fire_enqueues_inbox(settings):
    scheduler = _scheduler(settings)
    try:
        job = scheduler.add("ضربة", "اكتب تقرير", "123", every_minutes=5)
        scheduler.tick_now(job["id"])
        db = Database(settings.db_path)
        pending = db.pending_inbox()
        assert pending and "اكتب تقرير" in pending[0]["prompt"]
        assert db.get_job(job["id"])["last_fired_at"]
    finally:
        scheduler.shutdown()


def test_remove(settings):
    scheduler = _scheduler(settings)
    try:
        job = scheduler.add("مؤقت", "جرب", "123", every_minutes=5)
        assert scheduler.remove(job["id"])
        assert scheduler.list() == []
    finally:
        scheduler.shutdown()


def test_ensure_default_jobs_creates_chase_and_review(settings):
    scheduler = _scheduler(settings)
    try:
        created = scheduler.ensure_default_jobs()
        assert "kik-promise-chase" in created
        assert "kik-weekly-review" in created
        # مش بيتكرر لو نداها تاني
        assert scheduler.ensure_default_jobs() == []
        ids = {job["id"] for job in scheduler.list()}
        assert {"kik-promise-chase", "kik-weekly-review"} <= ids
    finally:
        scheduler.shutdown()


def test_promise_chase_job_fires(settings):
    from kik.scheduler import fire_promise_chase

    db = Database(settings.db_path)
    db.init()
    db.add_promise("promise-x", "chat-9", "أراجع حاجة", "2020-01-01T00:00:00+00:00")
    chased = fire_promise_chase(str(settings.db_path), str(settings.self_dir))
    assert chased == 1
    assert db.pending_inbox()


def test_weekly_review_job_enqueues(settings):
    from kik.scheduler import fire_weekly_review

    assert fire_weekly_review(str(settings.db_path), "chat-7") is True
    db = Database(settings.db_path)
    db.init()
    inbox = db.pending_inbox()
    assert inbox and "المراجعة الأسبوعية" in inbox[0]["prompt"]
    assert inbox[0]["chat_id"] == "chat-7"
