"""اختبارات الاجتماعات: الإعلان شرط، والتسجيل والملخص والموافقة."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from kik import meeting_report
from kik.approvals import execute_pending, request_action
from kik.audio_capture import FakeRecorder
from kik.meeting_backends import StubBackend
from kik.meetings import (
    announcement_for,
    MeetingBot,
    MeetingStore,
    detect_platform,
    looks_like_meeting_url,
)

MEET_URL = "https://meet.google.com/abc-defg-hij"


def _bot(settings, backend=None, recorder=None, transcriber=None) -> MeetingBot:
    return MeetingBot(
        settings,
        backend=backend or StubBackend(),
        recorder=recorder or FakeRecorder(),
        transcriber=transcriber,
    )


def test_detect_platform():
    assert detect_platform(MEET_URL) == "meet"
    assert detect_platform("https://us02web.zoom.us/j/123") == "zoom"
    assert detect_platform("https://teams.microsoft.com/l/meetup-join/x") == "teams"
    assert detect_platform("https://example.com") == ""
    assert not looks_like_meeting_url("meet.google.com/abc")


def test_join_refuses_unknown_link(settings):
    ok, message = _bot(settings).join("https://example.com/hello")
    assert not ok and "مش لينك اجتماع" in message


def test_announcement_is_mandatory(settings):
    backend = StubBackend(announce_ok=False)
    ok, message = _bot(settings, backend=backend).join(MEET_URL)
    assert not ok
    assert "الإعلان شرط" in message
    assert backend.left is True
    assert backend.announced is False


def test_join_announce_record(settings):
    backend = StubBackend()
    recorder = FakeRecorder()
    bot = _bot(settings, backend=backend, recorder=recorder)
    ok, message = bot.join(MEET_URL, minutes=15)
    assert ok, message
    assert backend.announced is True
    assert backend.announcement == announcement_for(settings)
    assert recorder.started is True
    record = bot.store.last_open()
    assert record is not None and record.status == "recording"
    assert record.announcement_sent is True
    assert record.participants == ["صاحب الحساب", "سارة", "محمد"]


def test_recorder_failure_after_announcement_leaves(settings):
    backend = StubBackend()
    bot = _bot(settings, backend=backend, recorder=FakeRecorder(fail=True))
    ok, message = bot.join(MEET_URL)
    assert not ok and "التسجيل ماشتغلش" in message
    assert backend.left is True


def test_stop_marks_finished(settings):
    backend = StubBackend()
    recorder = FakeRecorder()
    bot = _bot(settings, backend=backend, recorder=recorder)
    bot.join(MEET_URL)
    ok, message = bot.stop()
    assert ok, message
    assert recorder.stopped is True
    assert bot.store.last_open() is None


def test_store_roundtrip(settings, tmp_path):
    store = MeetingStore(tmp_path / "meetings")
    bot = _bot(settings, backend=StubBackend(), recorder=FakeRecorder())
    bot.store = store
    bot.join(MEET_URL)
    record = store.last_open()
    assert record is not None
    assert store.load(record.id).url == MEET_URL


def test_finish_builds_report_with_timestamps(settings, monkeypatch):
    bot = _bot(settings, backend=StubBackend(), recorder=FakeRecorder())
    bot.join(MEET_URL)
    record = bot.store.last_open()
    audio = Path(record.audio_path)

    segments = [
        {"start": 0.0, "end": 4.0, "text": "ازيك يا جماعة", "speaker": "متكلم 1"},
        {"start": 9.0, "end": 12.0, "text": "اتفقنا نعمل المراجعة الأسبوع الجاي", "speaker": "متكلم 2"},
    ]
    monkeypatch.setattr(
        meeting_report, "transcribe_segments", lambda path, s: (segments, "")
    )
    ok, report = bot.finish()
    assert ok, report
    assert "[00:00] متكلم 1: ازيك يا جماعة" in report
    assert "عدد الحضور: 3" in report
    assert "اتفقنا نعمل المراجعة" in report
    assert "الإعلان إن الاجتماع بيتسجل: اتقال" in report
    assert audio.exists()
    assert Path(record.report_path).exists() if record.report_path else True


def test_finish_without_segments_uses_plain_transcript(settings, monkeypatch):
    plain = lambda path, s: ("كلام الاجتماع كله في نص واحد", "اتفرّغ بـ local")  # noqa: E731
    bot = _bot(settings, backend=StubBackend(), recorder=FakeRecorder(), transcriber=plain)
    bot.join(MEET_URL)
    monkeypatch.setattr(meeting_report, "transcribe_segments", lambda path, s: ([], "faster-whisper مش متسطب"))
    ok, report = bot.finish()
    assert ok, report
    assert "من غير وقت ولا فصل متحدثين" in report


def test_finish_without_audio(settings):
    bot = _bot(settings)
    ok, message = bot.finish("mtg-مفيش")
    assert not ok and "مفيش اجتماع" in message


def test_speaker_labels_alternate_on_gaps():
    rows = [
        {"start": 0.0, "end": 2.0, "text": "أ"},
        {"start": 2.2, "end": 4.0, "text": "ب"},
        {"start": 8.0, "end": 9.0, "text": "ج"},
        {"start": 9.2, "end": 10.0, "text": "د"},
    ]
    labelled = meeting_report.label_speakers(rows)
    assert [row["speaker"] for row in labelled] == ["متكلم 1", "متكلم 1", "متكلم 2", "متكلم 2"]


def test_join_needs_confirmation(settings, monkeypatch):
    pending_id = request_action(
        _db(settings), "meeting_join", "test", "دخول اجتماع", {"url": MEET_URL, "minutes": 10}
    )
    called = {}

    def fake_join(self, url, minutes=60):
        called["url"] = url
        called["minutes"] = minutes
        return True, "دخلت (تجربة)"

    monkeypatch.setattr(MeetingBot, "join", fake_join)
    ok, message = execute_pending(settings, _db(settings), pending_id)
    assert ok, message
    assert called == {"url": MEET_URL, "minutes": 10}


def _db(settings):
    from kik.db import Database

    db = Database(settings.db_path)
    db.init()
    return db
