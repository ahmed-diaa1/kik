from __future__ import annotations

from kik.approvals import (
    cancel_pending,
    execute_pending,
    format_pending,
    request_action,
)
from kik.db import Database
from kik.stubs import StubGoogle


def _db(settings):
    db = Database(settings.db_path)
    db.init()
    return db


def test_send_executes_exactly_once(settings):
    db = _db(settings)
    stub = StubGoogle()
    pending_id = request_action(
        db, "gmail_send", "chat", "إرسال إيميل", {"to": "a@b.com", "subject": "s", "body": "b"}
    )
    ok, message = execute_pending(settings, db, pending_id, stub)
    assert ok and "a@b.com" in message
    assert len(stub.sent()) == 1
    assert db.get_pending(pending_id)["status"] == "done"

    again, _ = execute_pending(settings, db, pending_id, stub)
    assert not again
    assert len(stub.sent()) == 1, "الإيميل اتبعت مرتين!"


def test_cancel_prevents_send(settings):
    db = _db(settings)
    stub = StubGoogle()
    pending_id = request_action(
        db, "gmail_send", "chat", "إرسال", {"to": "a@b.com", "subject": "s", "body": "b"}
    )
    ok, _ = cancel_pending(db, pending_id)
    assert ok
    assert db.get_pending(pending_id)["status"] == "cancelled"

    executed, message = execute_pending(settings, db, pending_id, stub)
    assert not executed and "cancelled" in message
    assert stub.sent() == []


def test_unknown_pending_id(settings):
    db = _db(settings)
    ok, message = execute_pending(settings, db, "act-doesnotexist", StubGoogle())
    assert not ok and "مفيش" in message


def test_draft_executes(settings):
    db = _db(settings)
    stub = StubGoogle()
    pending_id = request_action(
        db, "gmail_draft", "chat", "مسودة", {"to": "a@b.com", "subject": "s", "body": "b"}
    )
    ok, message = execute_pending(settings, db, pending_id, stub)
    assert ok and "draft-1" in message
    assert [call[0] for call in stub.calls] == ["create_draft"]


def test_calendar_event_executes(settings):
    db = _db(settings)
    stub = StubGoogle()
    pending_id = request_action(
        db,
        "calendar_event",
        "chat",
        "موعد",
        {
            "summary": "مذاكرة",
            "start_iso": "2026-12-14T10:00:00",
            "end_iso": "2026-12-14T11:00:00",
            "attendees": ["a@b.com"],
        },
    )
    ok, message = execute_pending(settings, db, pending_id, stub)
    assert ok and "evt-new" in message
    assert len(stub.created_events()) == 1


def test_purchase_never_executes(settings):
    db = _db(settings)
    stub = StubGoogle()
    pending_id = request_action(
        db, "purchase", "chat", "شراء", {"item": "كتاب", "amount": 250, "currency": "EGP"}
    )
    ok, message = execute_pending(settings, db, pending_id, stub)
    assert not ok
    assert "مش موصول" in message
    assert db.get_pending(pending_id)["status"] == "blocked"
    assert stub.calls == []


def test_execute_without_google_client(settings):
    db = _db(settings)
    pending_id = request_action(
        db, "gmail_send", "chat", "إرسال", {"to": "a@b.com", "subject": "s", "body": "b"}
    )
    ok, message = execute_pending(settings, db, pending_id, None)
    assert not ok and "مافيش حاجة اتنفذت" in message


def test_google_error_marks_failed(settings):
    class Failing:
        def send_message(self, **kwargs):
            from kik.google_api import GoogleApiError

            raise GoogleApiError("جوجل رفض الصلاحية.")

    db = _db(settings)
    pending_id = request_action(
        db, "gmail_send", "chat", "إرسال", {"to": "a@b.com", "subject": "s", "body": "b"}
    )
    ok, message = execute_pending(settings, db, pending_id, Failing())
    assert not ok and "رفض" in message
    assert db.get_pending(pending_id)["status"] == "failed"


def test_format_pending(settings):
    db = _db(settings)
    assert "مفيش" in format_pending(db.list_pending())
    request_action(db, "gmail_send", "chat", "إرسال إيميل لتامر", {"to": "t@b.com"})
    text = format_pending(db.list_pending())
    assert "إرسال إيميل لتامر" in text and "act-" in text


def test_unknown_kind_rejected(settings):
    import pytest

    db = _db(settings)
    with pytest.raises(ValueError):
        request_action(db, "delete_everything", "chat", "خطر", {})
