"""وضع الدعم الفني: تحذير الأوامر الخطيرة، نظامه، والمصدر."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from kik import tech_support as ts


@pytest.mark.parametrize(
    "command",
    [
        "sudo rm -rf /",
        "rm -rf ~",
        "format C:",
        "diskpart",
        "dd if=/dev/zero of=/dev/sda",
        "git reset --hard HEAD~3",
        "DROP DATABASE users;",
        "shutdown /s /t 0",
        "mkfs.ext4 /dev/sdb1",
    ],
)
def test_dangerous_commands_are_caught(command):
    assert ts.find_dangerous(command), command


@pytest.mark.parametrize(
    "command",
    ["ls -la", "pip install requests", "git status", "cd ~/projects", "cat notes.txt"],
)
def test_safe_commands_are_not_flagged(command):
    assert ts.find_dangerous(command) == []


def test_guard_warns_with_the_specific_risk():
    text = "شغّل ده:\nrm -rf /"
    guarded = ts.guard(text)
    assert "⚠️" in guarded
    assert "مجلد النظام" in guarded or "بيت المستخدم" in guarded
    assert "نسخة احتياطية" in guarded


def test_guard_does_not_double_warn():
    text = "⚠️ تحذير: ده هيمسح كل حاجة\nrm -rf /"
    assert ts.guard(text) == text


def test_guard_leaves_safe_answer_alone():
    text = "السبب إن الباكدج مش متسطّب. شغّل: pip install requests"
    assert ts.guard(text) == text


def test_guard_asks_for_platform_when_unknown(settings):
    text = "شغّل: winget install Python.Python.3.12\nأو: sudo apt install python3"
    guarded = ts.guard(text, settings)
    assert "نظامك" in guarded or "نظام معين" in guarded


def test_guard_skips_platform_note_when_known(settings):
    ts.record_platform(settings, "ويندوز", "11")
    guarded = ts.guard("شغّل: winget install Python.Python.3.12", settings)
    assert "مش متأكد إنت على إيه" not in guarded


def test_record_platform_normalizes_arabic_alias(settings):
    platform = ts.record_platform(settings, "ويندوز", "11")
    assert platform.system == "windows" and platform.version == "11"
    assert ts.load_platform(settings).label.startswith("ويندوز")


def test_record_platform_rejects_unknown(settings):
    with pytest.raises(ValueError):
        ts.record_platform(settings, "beos")


def test_known_platforms_mentions_laptop_and_user_device(settings):
    text = ts.known_platforms(settings)
    assert "اللابتوب" in text and "مش معروف" in text
    ts.record_platform(settings, "kali", "2024.4")
    assert "كالي" in ts.known_platforms(settings)


def test_platform_needed_for_technical_question(settings):
    needed, message = ts.platform_needed("مش عارف أسطّب البرنامج ده", settings)
    assert needed is True
    assert "ويندوز" in message or "إصدار" in message


def test_platform_not_needed_when_known(settings):
    ts.record_platform(settings, "android", "14")
    needed, _ = ts.platform_needed("التطبيق مش شغال", settings)
    assert needed is False


def test_platform_not_needed_for_casual_question(settings):
    needed, _ = ts.platform_needed("ازيك النهارده", settings)
    assert needed is False


def test_official_sources_recognized():
    text = "الحل من هنا https://support.microsoft.com/en-us/windows/x ومدونة https://random.blog/x"
    assert ts.official_sources(text) == ["https://support.microsoft.com/en-us/windows/x"]


def test_review_reports_missing_source_and_warning(settings):
    answer = "شغّل sudo apt install python3"
    result = ts.review(answer, settings)
    assert result["has_commands"] is True
    assert result["sources"] == []
    assert result["risky"] == []


def test_review_flags_risky_without_warning(settings):
    result = ts.review("نظّف المكان: rm -rf ~", settings)
    assert result["risky"] and result["warned"] is False


def test_explain_prompt_has_the_rules():
    text = ts.explain_prompt()
    for needle in ("السبب", "خطوات مرقّمة", "تحذير", "المصدر", "مش متأكد"):
        assert needle in text


def test_my_platform_tool(settings, call_tool):
    answer = call_tool("my_platform")
    assert "اللابتوب" in answer


def test_set_my_platform_tool(settings, call_tool):
    answer = call_tool("set_my_platform", system="ويندوز", version="11")
    assert "اتسجّل" in answer
    assert ts.load_platform(settings).system == "windows"


def test_set_my_platform_tool_rejects_unknown(settings, call_tool):
    answer = call_tool("set_my_platform", system="beos")
    assert "مش معروف" in answer


def test_check_tech_answer_tool_flags_missing_warning(settings, call_tool):
    answer = call_tool("check_tech_answer", answer="شغّل rm -rf ~")
    assert "أمر خطير" in answer


def test_check_tech_answer_tool_flags_missing_source(settings, call_tool):
    answer = call_tool("check_tech_answer", answer="شغّل sudo apt install python3")
    assert "مصدر" in answer


def test_check_tech_answer_tool_accepts_good_answer(settings, call_tool):
    ts.record_platform(settings, "kali", "2024.4")
    good = (
        "السبب إن الباكدج ناقص.\n"
        "1. sudo apt update\n"
        "المصدر: https://www.kali.org/docs/"
    )
    answer = call_tool("check_tech_answer", answer=good)
    assert "تمام" in answer


def test_platform_question_needed_tool(settings, call_tool):
    answer = call_tool("platform_question_needed", question="مش عارف أسطّب البرنامج")
    assert "لازم تسأله" in answer


def test_finish_answer_adds_warning_and_model_line(settings):
    from kik.runner import TurnResult, finish_answer

    result = TurnResult(
        output="شغّل ده: rm -rf ~",
        quality="",
        route="general",
        reason="",
        model="stub",
        attempts=[],
        usage="",
        messages=[],
        label="stub (موديل وهمي للاختبار)",
    )
    text = finish_answer(result.output, result, settings)
    assert "⚠️" in text and "الموديل" in text


def test_instructions_carry_tech_rules(settings):
    from kik.agent_factory import build_deps, build_instructions

    deps = build_deps(settings, with_scheduler=False)
    text = build_instructions(SimpleNamespace(deps=deps))
    assert "وضع الدعم الفني" in text
    assert "الأجهزة اللي أعرفها" in text
