from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from kik.db import Database
from kik.promises import PromiseError, PromiseLedger, human_due, parse_due
from kik.self_model import SelfModel


@pytest.fixture
def ledger(settings):
    db = Database(settings.db_path)
    db.init()
    return PromiseLedger(db, settings)


@pytest.fixture
def model(settings):
    store = SelfModel(settings.self_dir, git_enabled=False)
    store.init()
    return store


def test_parse_relative_hours(settings):
    due = parse_due("+2h", settings)
    moment = datetime.fromisoformat(due)
    assert moment > datetime.now(moment.tzinfo)


def test_parse_relative_days(settings):
    due = parse_due("+3d", settings)
    moment = datetime.fromisoformat(due)
    assert moment > datetime.now(moment.tzinfo) + timedelta(days=2)


def test_parse_iso(settings):
    due = parse_due("2026-12-14T18:00", settings)
    assert due.startswith("2026-12-14T18:00")


def test_parse_bad_value(settings):
    with pytest.raises(PromiseError):
        parse_due("بكرة الصبح", settings)


def test_parse_empty(settings):
    with pytest.raises(PromiseError):
        parse_due("", settings)


def test_human_due_future_and_past(settings):
    future = (datetime.now().astimezone() + timedelta(hours=3)).isoformat()
    assert "بعد" in human_due(future, settings)
    past = (datetime.now().astimezone() - timedelta(hours=5)).isoformat()
    assert "فات" in human_due(past, settings)


def test_add_requires_text(ledger):
    with pytest.raises(PromiseError):
        ledger.add("   ", "+2h", "chat")


def test_add_and_list(ledger):
    promise = ledger.add("أراجع أرقام الأسبوع", "+1d", "chat", why="مراجعة")
    assert promise["id"].startswith("promise-")
    assert promise["status"] == "open"
    rows = ledger.list()
    assert len(rows) == 1 and rows[0]["text"] == "أراجع أرقام الأسبوع"
    assert "أراجع أرقام الأسبوع" in ledger.format()


def test_done(ledger):
    promise = ledger.add("أعمل حاجة", "+1h", "chat")
    ok, message = ledger.done(promise["id"])
    assert ok and "اتنفذ" in message
    assert ledger.stats()["done"] == 1
    again, message = ledger.done(promise["id"])
    assert not again and "حالته" in message


def test_drop_needs_reason(ledger, model):
    promise = ledger.add("أعمل حاجة", "+1h", "chat")
    ok, message = ledger.drop(promise["id"], "لأ")
    assert not ok and "سبب" in message
    assert ledger.stats()["open"] == 1


def test_drop_writes_failure_to_self_model(ledger, model):
    promise = ledger.add("أبعت التقرير", "+1h", "chat")
    ok, message = ledger.drop(promise["id"], "الملف مش جاهز لسه والبيانات ناقصة", model)
    assert ok
    assert ledger.stats()["dropped"] == 1
    failures = model.read().split("## فين فشلت", 1)[1]
    assert "أبعت التقرير" in failures


def test_due_only_returns_overdue(ledger):
    future = ledger.add("بعيد", "+5d", "chat")
    past = ledger.add("قريب", "+1h", "chat")
    ledger.db.update_promise(past["id"], due_at="2020-01-01T00:00:00+00:00")
    due = ledger.due()
    assert [row["id"] for row in due] == [past["id"]]
    assert future["id"] not in [row["id"] for row in due]


def test_chase_enqueues_and_counts(ledger, model):
    promise = ledger.add("أراجع الكود", "+1h", "chat-1")
    ledger.db.update_promise(promise["id"], due_at="2020-01-01T00:00:00+00:00")

    chased = ledger.chase(model)
    assert len(chased) == 1
    assert chased[0]["chase_count"] == 1

    inbox = ledger.db.pending_inbox()
    assert inbox and "أراجع الكود" in inbox[0]["prompt"]
    assert inbox[0]["chat_id"] == "chat-1"


def test_chase_escalates_after_three(ledger, model):
    promise = ledger.add("حاجة بتتأجل", "+1h", "chat")
    ledger.db.update_promise(promise["id"], due_at="2020-01-01T00:00:00+00:00")
    for _ in range(3):
        ledger.chase(model)
    failures = model.read().split("## فين فشلت", 1)[1]
    assert "وعد متأخر 3 مرات" in failures


def test_chase_ignores_future(ledger, model):
    ledger.add("بعيد", "+5d", "chat")
    assert ledger.chase(model) == []


def test_stats(ledger):
    first = ledger.add("أ", "+1h", "chat")
    second = ledger.add("ب", "+1h", "chat")
    ledger.done(first["id"])
    ledger.drop(second["id"], "مش هينفع أعملها الأسبوع ده")
    stats = ledger.stats()
    assert stats["done"] == 1 and stats["dropped"] == 1 and stats["open"] == 0
