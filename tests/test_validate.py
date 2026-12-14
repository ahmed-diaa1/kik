"""طبقة التحقق: بتمشي على كل رد وبتقول المشكلة بصراحة."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

from kik.validate import arabic_ratio, format_notes, tool_calls_in, validate_output


def test_arabic_ratio_ignores_code_and_urls():
    text = "الرد ده بالمصري https://example.com/x `code`"
    assert arabic_ratio(text) > 0.5


def test_english_answer_is_flagged(settings):
    problems = validate_output("This is the answer.", replace(settings, reply_language="ar-eg"))
    assert any(problem.code == "language" for problem in problems)


def test_arabic_answer_passes(settings):
    problems = validate_output("أيوه، ده اللي حصل.", replace(settings, reply_language="ar-eg"))
    assert problems == []


def test_claim_without_tool_is_flagged(settings):
    problems = validate_output("تم إرسال الملف.", replace(settings, reply_language="ar-eg"), turn=None)
    assert any(problem.code == "claim_without_action" for problem in problems)


def test_claim_with_tool_passes(settings):
    turn = SimpleNamespace(tool_calls=[{"name": "write_file"}])
    problems = validate_output("تم إرسال الملف.", replace(settings, reply_language="ar-eg"), turn=turn)
    assert not any(problem.code == "claim_without_action" for problem in problems)


def test_money_without_approval_is_flagged(settings):
    problems = validate_output("اشتريت التذكرة.", replace(settings, reply_language="ar-eg"))
    assert any(problem.code == "money" for problem in problems)


def test_money_with_approval_passes(settings):
    problems = validate_output("لو موافق أشتري التذكرة؟", replace(settings, reply_language="ar-eg"))
    assert not any(problem.code == "money" for problem in problems)


def test_empty_answer_is_flagged(settings):
    assert validate_output("   ", settings)[0].code == "empty"


def test_auto_language_follows_user_text(settings):
    problems = validate_output("This is fine.", replace(settings, reply_language="auto"), user_text="عايز إيه؟")
    assert any(problem.code == "language" for problem in problems)


def test_format_notes_is_short(settings):
    problems = validate_output("تم.", replace(settings, reply_language="ar-eg"))
    note = format_notes(problems)
    assert note.startswith("\n\n⚠️") and len(note.splitlines()) <= 3


def test_finish_answer_appends_note(settings):
    from kik.runner import finish_answer

    out = finish_answer("This is done.", None, replace(settings, reply_language="ar-eg"))
    assert "⚠️ تحقق آلي" in out
