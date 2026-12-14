"""معايير الإنجاز: قراءة القسم، الفحص، التسجيل، والشرط الناقص اللي بيتقال.

الفكرة اللي بتتفحص هنا: كل مهارة فيها شروط مكتوبة، وكيك مش بيسلّم تقرير
قبل ما يعدي على كل شرط، والشرط اللي ما اتحققش بيظهر بالاسم في الرد نفسه.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from kik.completion import (
    Check,
    CompletionLog,
    Entry,
    completions_path,
    failure_lines,
    parse_criteria,
    parse_evidence,
    render,
    skills_without_criteria,
)
from kik.skills import get_skill, parse_skill
from kik.validate import completion_problems, validate_output

CRITERIA_BLOCK = """
## معايير الإنجاز (Completion criteria)

1. أول سطر لوحده بيوقف السكرول.
2. كل فكرة في فقرة واحدة.
"""


def write_skill(directory: Path, name: str, extra: str = CRITERIA_BLOCK) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.md"
    path.write_text(
        f"---\nname: {name}\ntitle: عنوان {name}\nwhen: لما يحتاجها\n---\n\n"
        f"# المحتوى\nخطوة واحدة.\n{extra}",
        encoding="utf-8",
    )
    return path


def sample_check(skill: str = "demo", failed: bool = False) -> Check:
    entries = [
        Entry(1, "أول سطر لوحده بيوقف السكرول", True, "بدأت بسؤال"),
        Entry(2, "كل فكرة في فقرة واحدة", not failed, "فقرة لكل فكرة"),
    ]
    return Check(skill=skill, entries=entries, chat_id="test", ts="2026-12-14T15:00:00")


def trace_with(skill: str, check: Check | None):
    from kik.deps import TurnTrace

    trace = TurnTrace()
    trace.skill_loaded(skill)
    if check is not None:
        trace.add(check)
    return trace


# ---------- قراءة القسم ----------


def test_parse_criteria_reads_numbered_items():
    criteria = parse_criteria(CRITERIA_BLOCK)
    assert criteria == ["أول سطر لوحده بيوقف السكرول.", "كل فكرة في فقرة واحدة."]


def test_parse_criteria_accepts_english_heading():
    body = "## Completion Criteria\n\n1. الشرط الأول.\n2. الشرط التاني.\n"
    assert len(parse_criteria(body)) == 2


def test_parse_criteria_accepts_bullets_and_strips_bold():
    body = "## معايير الإنجاز\n\n- **الشرط الأول** مكتوب.\n* الشرط التاني.\n"
    criteria = parse_criteria(body)
    assert criteria == ["الشرط الأول مكتوب.", "الشرط التاني."]


def test_parse_criteria_stops_at_next_section():
    body = (
        "## معايير الإنجاز\n\n1. شرط.\n\n"
        "## حاجات تانية\n\n1. ده مش شرط إنجاز.\n"
    )
    assert parse_criteria(body) == ["شرط."]


def test_parse_criteria_without_section_is_empty():
    assert parse_criteria("# عنوان\n\n1. خطوة عادية.\n") == []


def test_parse_criteria_survives_prose_between_items():
    body = "## معايير الإنجاز\n\n1. شرط.\nده كلام شرح بين السطور.\n2. شرط تاني.\n"
    assert parse_criteria(body) == ["شرط.", "شرط تاني."]


def test_skill_carries_criteria(tmp_path):
    path = write_skill(tmp_path, "demo")
    skill = parse_skill(path)
    assert skill.criteria == ("أول سطر لوحده بيوقف السكرول.", "كل فكرة في فقرة واحدة.")
    assert skill.criteria_text().startswith("1. أول سطر")


def test_skill_without_criteria_has_empty_tuple(tmp_path):
    path = write_skill(tmp_path, "plain", extra="")
    assert parse_skill(path).criteria == ()


def test_every_shipped_skill_has_criteria():
    """قاعدة النسخة: مفيش مهارة بتتوزع من غير معايير إنجاز."""
    shipped = Path("skills")
    missing = []
    for path in sorted(shipped.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        skill = parse_skill(path)
        if len(skill.criteria) < 3:
            missing.append(f"{skill.name}: {len(skill.criteria)}")
    assert not missing, "مهارات من غير معايير إنجاز كفاية: " + "، ".join(missing)


# ---------- تحويل كلام الموديل لسطور ----------


def test_parse_evidence_marks_met_and_failed():
    criteria = ["شرط أول", "شرط تاني"]
    entries, missing, unknown = parse_evidence(criteria, "1: عملته\n2!: فشل لأن الملف ناقص")
    assert missing == [] and unknown == []
    assert entries[0].met is True and entries[0].evidence == "عملته"
    assert entries[1].met is False and entries[1].evidence == "فشل لأن الملف ناقص"


def test_parse_evidence_reports_missing_indexes():
    entries, missing, _unknown = parse_evidence(["أ", "ب", "ج"], "1: تمام")
    assert len(entries) == 1
    assert missing == [2, 3]


def test_parse_evidence_reports_unknown_numbers():
    _entries, _missing, unknown = parse_evidence(["أ"], "1: تمام\n7: مش موجود")
    assert unknown == [7]


def test_parse_evidence_ignores_free_prose():
    entries, missing, _unknown = parse_evidence(["أ", "ب"], "كتبت بوست حلو\n1: تمام\n2: تمام")
    assert len(entries) == 2 and missing == []


def test_parse_evidence_accepts_bullet_prefix():
    entries, missing, _unknown = parse_evidence(["أ"], "- 1: تمام")
    assert len(entries) == 1 and missing == []


# ---------- العرض ----------


def test_render_shows_marks_and_failure_instruction():
    block = render(sample_check(failed=True))
    assert "✅ 1." in block and "❌ 2." in block
    assert "لازم تسميه في تقريرك" in block


def test_render_all_met_says_so():
    block = render(sample_check())
    assert "2/2 تمام" in block and "كل المعايير اتحققت" in block


def test_failure_lines_name_the_criterion():
    lines = failure_lines(sample_check(failed=True))
    assert lines and "كل فكرة في فقرة واحدة" in lines[0]


# ---------- السجل ----------


def test_log_records_and_reads_back(tmp_path):
    log = CompletionLog(tmp_path / "completions.jsonl")
    log.record(sample_check())
    rows = log.recent()
    assert len(rows) == 1 and rows[0]["skill"] == "demo" and rows[0]["ok"] is True


def test_log_stats_counts_failures(tmp_path):
    log = CompletionLog(tmp_path / "completions.jsonl")
    log.record(sample_check())
    log.record(sample_check(failed=True))
    stats = log.stats()
    assert stats["total"] == 2 and stats["failed"] == 1
    assert stats["skills"] == ["demo"]


def test_log_survives_broken_lines(tmp_path):
    path = tmp_path / "completions.jsonl"
    path.write_text("مش JSON\n" + '{"skill": "demo", "ok": true}\n', encoding="utf-8")
    rows = CompletionLog(path).recent()
    assert len(rows) == 1


def test_completions_path_is_inside_self(settings):
    assert "self" in str(completions_path(settings))


# ---------- الأداة ----------


def tool_functions(settings):
    from kik.agent_factory import build_deps
    from kik.tools.completion_tools import register_completion_tools
    from kik.tools.skills_tools import register_skills_tools

    captured = {}

    class FakeAgent:
        def tool(self, func):
            captured[func.__name__] = func
            return func

    register_completion_tools(FakeAgent())
    register_skills_tools(FakeAgent())
    deps = build_deps(settings, with_scheduler=False)
    return captured, deps


def test_tool_refuses_incomplete_evidence(settings, tmp_path):
    settings = replace(settings, repo_root=tmp_path)
    write_skill(Path(settings.repo_root) / "skills", "demo")
    captured, deps = tool_functions(settings)
    ctx = SimpleNamespace(deps=deps)
    answer = captured["check_completion"](ctx, "demo", "1: تمام")
    assert "من غير إجابة" in answer
    assert deps.trace.completions == {}


def test_tool_records_complete_check(settings, tmp_path):
    settings = replace(settings, repo_root=tmp_path)
    write_skill(Path(settings.repo_root) / "skills", "demo")
    captured, deps = tool_functions(settings)
    ctx = SimpleNamespace(deps=deps)
    answer = captured["check_completion"](ctx, "demo", "1: تمام\n2!: مش تمام")
    assert "مش متحقق" in answer
    assert deps.trace.completions["demo"].failed
    assert CompletionLog(completions_path(settings)).recent()


def test_tool_unknown_skill(settings, tmp_path):
    settings = replace(settings, repo_root=tmp_path)
    captured, deps = tool_functions(settings)
    answer = captured["check_completion"](SimpleNamespace(deps=deps), "nope", "1: تمام")
    assert "مفيش مهارة" in answer


def test_tool_skill_without_criteria(settings, tmp_path):
    settings = replace(settings, repo_root=tmp_path)
    write_skill(Path(settings.repo_root) / "skills", "plain", extra="")
    captured, deps = tool_functions(settings)
    answer = captured["check_completion"](SimpleNamespace(deps=deps), "plain", "1: تمام")
    assert "ملهاش قسم معايير" in answer


def test_tool_rejects_unknown_numbers(settings, tmp_path):
    settings = replace(settings, repo_root=tmp_path)
    write_skill(Path(settings.repo_root) / "skills", "demo")
    captured, deps = tool_functions(settings)
    answer = captured["check_completion"](SimpleNamespace(deps=deps), "demo", "1: تمام\n2: تمام\n9: زيادة")
    assert "أرقام مش في معايير" in answer


def test_load_skill_puts_skill_on_trace(settings, tmp_path):
    settings = replace(settings, repo_root=tmp_path)
    write_skill(Path(settings.repo_root) / "skills", "demo")
    captured, deps = tool_functions(settings)
    body = captured["load_skill"](SimpleNamespace(deps=deps), "demo")
    assert "check_completion" in body
    assert deps.trace.skills_loaded == ["demo"]


# ---------- طبقة التحقق ----------


def test_validate_flags_loaded_skill_without_check(settings):
    trace = trace_with("demo", None)
    problems = validate_output(
        "البوست جاهز.", replace(settings, reply_language="ar-eg"), trace=trace
    )
    assert any(problem.code == "completion_missing" for problem in problems)


def test_validate_passes_when_all_criteria_met(settings):
    trace = trace_with("demo", sample_check())
    problems = validate_output(
        "البوست جاهز.", replace(settings, reply_language="ar-eg"), trace=trace
    )
    assert not any(problem.code.startswith("completion") for problem in problems)


def test_validate_flags_silent_failure(settings):
    trace = trace_with("demo", sample_check(failed=True))
    problems = validate_output(
        "خلصت البوست وكله تمام.", replace(settings, reply_language="ar-eg"), trace=trace
    )
    codes = [problem.code for problem in problems]
    assert "completion_failed" in codes
    message = next(problem.message for problem in problems if problem.code == "completion_failed")
    assert "كل فكرة في فقرة واحدة" in message


def test_validate_passes_when_report_names_the_failed_item(settings):
    trace = trace_with("demo", sample_check(failed=True))
    answer = (
        "البوست جاهز. معيار كل فكرة في فقرة واحدة لسه مش متحقق، "
        "لأن الفقرتين اتدمجوا في فقرة واحدة."
    )
    problems = validate_output(answer, replace(settings, reply_language="ar-eg"), trace=trace)
    assert not any(problem.code.startswith("completion") for problem in problems)


def test_validate_without_trace_is_unchanged(settings):
    problems = validate_output("أيوه، ده اللي حصل.", replace(settings, reply_language="ar-eg"))
    assert problems == []


def test_completion_problems_ignores_trace_without_skills():
    from kik.deps import TurnTrace

    assert completion_problems("تم.", TurnTrace()) == []


def test_trace_reset_clears_turn_state():
    trace = trace_with("demo", sample_check())
    trace.reset()
    assert trace.skills_loaded == [] and trace.completions == {}


def test_run_turn_carries_trace_into_the_answer(settings, tmp_path):
    """الدور نفسه: الأثر بيتفضّى، بيتشال في النتيجة، والرد بيسمّي الناقص."""
    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        TextPart,
        ToolCallPart,
        ToolReturnPart,
    )
    from pydantic_ai.models.function import FunctionModel

    from kik.agent_factory import build_agent, build_deps
    from kik.router import Router
    from kik.runner import finish_answer, run_turn

    settings = replace(settings, repo_root=tmp_path)
    write_skill(Path(settings.repo_root) / "skills", "demo")

    def script(messages, info):
        returns = [
            part
            for message in messages
            if isinstance(message, ModelRequest)
            for part in message.parts
            if isinstance(part, ToolReturnPart)
        ]
        if not returns:
            return ModelResponse(
                parts=[ToolCallPart("load_skill", {"name": "demo"}, tool_call_id="c1")]
            )
        return ModelResponse(parts=[TextPart("البوست جاهز وكله تمام.")])

    model = FunctionModel(script)
    agent = build_agent(settings, model=model)
    deps = build_deps(settings, with_scheduler=False)
    router = Router(
        settings,
        routes={"general": {"model": "stub", "fallback": []}},
        builder=lambda name: model,
        available=lambda name: True,
        enabled=True,
    )
    turn = run_turn(agent, deps, router, "test", "اكتبلي بوست")
    assert turn.trace.skills_loaded == ["demo"]
    final = finish_answer(turn.output, turn, settings)
    assert "ما اتحققتش من معايير إنجازها" in final


# ---------- آخر الطريق: الرد نفسه ----------


def test_finish_answer_names_failed_criterion(settings):
    from kik.runner import TurnResult, finish_answer

    turn = TurnResult(
        output="البوست جاهز وكله تمام.",
        route="general",
        reason="",
        model="stub",
        trace=trace_with("demo", sample_check(failed=True)),
    )
    final = finish_answer(turn.output, turn, replace(settings, reply_language="ar-eg"))
    assert "كل فكرة في فقرة واحدة" in final


def test_finish_answer_names_missing_check(settings):
    from kik.runner import TurnResult, finish_answer

    turn = TurnResult(
        output="البوست جاهز.",
        route="general",
        reason="",
        model="stub",
        trace=trace_with("demo", None),
    )
    final = finish_answer(turn.output, turn, replace(settings, reply_language="ar-eg"))
    assert "ما اتحققتش من معايير إنجازها" in final


# ---------- أدوات الأوامر ----------


def test_skill_check_passes_for_shipped_skills(settings):
    from kik.cli import cmd_skill

    assert cmd_skill(settings, "check") == 0


def test_skill_check_flags_skill_without_criteria(settings, tmp_path, capsys):
    from kik.cli import cmd_skill

    settings = replace(settings, repo_root=tmp_path)
    write_skill(Path(settings.repo_root) / "skills", "plain", extra="")
    assert cmd_skill(settings, "check") == 1
    assert "من غير معايير" in capsys.readouterr().out


def test_skills_without_criteria_lists_gaps(settings, tmp_path):
    settings = replace(settings, repo_root=tmp_path)
    write_skill(Path(settings.repo_root) / "skills", "demo")
    write_skill(Path(settings.repo_root) / "skills", "plain", extra="")
    assert skills_without_criteria(settings) == ["plain"]


def test_cli_completion_prints_recent(settings, capsys):
    from kik.cli import cmd_completion

    log = CompletionLog(completions_path(settings))
    log.record(sample_check(failed=True))
    assert cmd_completion(settings) == 0
    out = capsys.readouterr().out
    assert "demo" in out and "مش متحقق" in out
