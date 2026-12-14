"""اختبارات ملخص الفيديو: أوقات، فصول، ملخص محلي، ومن غير رفع."""
from __future__ import annotations

from pathlib import Path

import pytest

from kik import video_summary as vs

SEGMENTS = [
    {"start": 0.0, "end": 4.0, "text": "أهلاً بيكم في الفيديو ده عن الشبكات"},
    {"start": 4.5, "end": 9.0, "text": "أول حاجة: المشكلة في الـ DNS"},
    {"start": 9.5, "end": 14.0, "text": "الحل إنك تشوف الـ resolver"},
    {"start": 30.0, "end": 34.0, "text": "بعد كده نيجي للـ firewall"},
    {"start": 34.5, "end": 38.0, "text": "الخلاصة: راجع الإعدادات الأول"},
]


def test_stamp():
    assert vs.stamp(0) == "00:00"
    assert vs.stamp(75) == "01:15"
    assert vs.stamp(3675) == "01:01:15"


def test_chapters_split_on_gap():
    parts = vs.chapters(SEGMENTS)
    assert len(parts) == 2
    assert parts[0]["start"] == 0.0
    assert parts[1]["start"] == 30.0


def test_key_points_pick_decisions():
    points = vs.key_points(SEGMENTS)
    texts = " ".join(row["text"] for row in points)
    assert "المشكلة" in texts and "الخلاصة" in texts


def test_report_has_timestamps_and_local_note(settings):
    body, path = vs.build_report(settings, "شبكات", SEGMENTS)
    assert "[00:09]" in body
    assert "## الفصول" in body
    assert "## النص الكامل (بوقته)" in body
    assert "مفيش صوت اترفع" in body
    assert Path(path).exists()


def test_report_without_segments(settings):
    body, _ = vs.build_report(settings, "فيديو", [], "نص عادي", "faster-whisper مش متسطب")
    assert "من غير أوقات" in body
    assert "faster-whisper مش متسطب" in body


def test_summarize_missing_file(settings):
    ok, message = vs.summarize(settings, "/tmp/مفيش-فيديو.mp4")
    assert not ok and "مفيش ملف" in message


def test_url_needs_ytdlp(settings, monkeypatch):
    monkeypatch.setattr(vs, "ytdlp_available", lambda: False)
    ok, message = vs.summarize(settings, "https://youtu.be/abc")
    assert not ok and "yt-dlp" in message


def test_summarize_local_file(settings, monkeypatch, tmp_path):
    video = tmp_path / "lesson.mp4"
    video.write_bytes(b"fake-video")

    def fake_extract(settings_arg, video_path, wav):
        wav.write_bytes(b"\x00" * 5000)
        return True, ""

    monkeypatch.setattr(vs, "extract_audio", fake_extract)
    monkeypatch.setattr(
        "kik.meeting_report.transcribe_segments", lambda path, s: (list(SEGMENTS), "")
    )
    ok, message = vs.summarize(settings, str(video), "درس شبكات")
    assert ok, message
    assert "درس شبكات" in message
    assert "[00:30]" in message


def test_summarize_falls_back_to_plain_transcript(settings, monkeypatch, tmp_path):
    video = tmp_path / "lesson.mp4"
    video.write_bytes(b"fake-video")
    monkeypatch.setattr(
        vs, "extract_audio", lambda s, v, wav: (wav.write_bytes(b"\x00" * 5000) or True, "")
    )
    monkeypatch.setattr("kik.meeting_report.transcribe_segments", lambda path, s: ([], "مش متسطب"))
    ok, message = vs.summarize(
        settings, str(video), "درس", transcriber=lambda path, s: ("نص من موديل", "openai")
    )
    assert ok, message
    assert "من غير أوقات" in message
