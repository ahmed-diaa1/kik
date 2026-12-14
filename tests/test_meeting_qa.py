"""اختبارات سؤال وجواب الاجتماعات: معنى، اقتباس، ومفيش ذكر."""
from __future__ import annotations

from pathlib import Path

from kik.meeting_qa import MeetingQA, expand, parse_transcript, score_row

TRANSCRIPT = """[00:00] متكلم 1: ازيك يا جماعة، نبدأ
[00:12] متكلم 2: المصروفات الشهرية زادت شوية
[00:30] متكلم 1: المبلغ اللي اتكلمنا عليه كان 5 آلاف
[01:05] متكلم 2: اتفقنا نعمل مراجعة الأسبوع الجاي
[01:40] متكلم 1: السيرفر واقع من الصبح
"""


def _meeting(settings, meeting_id="mtg-1") -> Path:
    folder = Path(settings.data_dir) / "meetings"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{meeting_id}.txt"
    path.write_text(TRANSCRIPT, encoding="utf-8")
    from kik.meetings import MeetingRecord, MeetingStore

    store = MeetingStore(folder)
    store.save(
        MeetingRecord(
            id=meeting_id,
            platform="meet",
            url="https://meet.google.com/x",
            status="finished",
            transcript_path=str(path),
        )
    )
    return path


def test_parse_transcript():
    path = Path("/tmp/t.txt")
    path.write_text(TRANSCRIPT, encoding="utf-8")
    rows = parse_transcript(path)
    assert len(rows) == 5
    assert rows[1]["stamp"] == "00:12"
    assert rows[1]["speaker"] == "متكلم 2"


def test_expand_finds_synonyms():
    words = expand("قالوا إيه عن الميزانية")
    assert "مصروفات" in words and "مبلغ" in words
    assert "budget" in words


def test_semantic_question_finds_other_word(settings):
    _meeting(settings)
    ok, answer = MeetingQA(settings).ask("قالوا إيه عن الميزانية")
    assert ok
    assert "المصروفات" in answer or "المبلغ" in answer
    assert "mtg-1" in answer
    assert "00:12" in answer or "00:30" in answer


def test_decision_question(settings):
    _meeting(settings)
    ok, answer = MeetingQA(settings).ask("اتفقوا على ايه")
    assert ok and "مراجعة" in answer


def test_not_mentioned_says_so(settings):
    _meeting(settings)
    ok, answer = MeetingQA(settings).ask("قالوا ايه عن السفر لأسوان")
    assert ok
    assert "مفيش ذكر" in answer


def test_no_transcripts(settings):
    ok, answer = MeetingQA(settings).ask("أي حاجة")
    assert not ok and "مفيش ترانسكريبتات" in answer


def test_filter_by_meeting(settings):
    _meeting(settings, "mtg-1")
    _meeting(settings, "mtg-2")
    ok, answer = MeetingQA(settings).ask("السيرفر", meeting_id="mtg-2")
    assert ok and "mtg-2" in answer and "mtg-1" not in answer


def test_score_prefers_matching_row():
    rows = parse_transcript(Path("/tmp/t2.txt")) if Path("/tmp/t2.txt").exists() else [
        {"stamp": "00:00", "speaker": "أ", "text": "المصروفات زادت"},
        {"stamp": "00:10", "speaker": "ب", "text": "السيرفر واقع"},
    ]
    words = expand("الميزانية")
    assert score_row(rows[0], words, rows) > score_row(rows[1], words, rows)
