"""اختبارات ملف الدروس: بيتحمّل مع الشخصية، وبيتضاف بالشكل."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from kik.agent_factory import build_instructions, load_lessons
from kik.tools.lessons_tools import append_lesson


def test_lessons_start_empty(settings):
    """النسخة اللي بتتوزع مافيهاش دروس حد."""
    assert load_lessons(settings) == ""


def test_lessons_are_in_the_prompt(settings):
    from pydantic_ai import RunContext

    from kik.agent_factory import build_deps

    deps = build_deps(settings, with_scheduler=False)
    ctx = RunContext(deps=deps, model=None, usage=None)  # type: ignore[arg-type]
    prompt = build_instructions(ctx)
    assert "انت كيك" in prompt


def test_append_lesson(settings, tmp_path):
    active = replace(settings, data_dir=tmp_path / "data")
    active.ensure_dirs()

    ok, message = append_lesson(
        active,
        situation="بعت فيديو 80 ميجا ومتبعتش",
        lesson="حد تيليجرام أصغر من كده",
        apply_how="أقسم الفيديو قبل الإرسال",
    )
    assert ok, message
    from kik.personalise import lessons_path

    body = lessons_path(active).read_text(encoding="utf-8")
    assert "بعت فيديو 80 ميجا" in body
    assert "**الموقف:**" in body and "**أعمله إزاي:**" in body
    assert "## 1." in body


def test_lesson_written_under_data_personal(settings, tmp_path):
    active = replace(settings, data_dir=tmp_path / "data")
    active.ensure_dirs()
    ok, message = append_lesson(active, "س", "د", "ط")
    assert ok, message
    from kik.personalise import lessons_path

    assert lessons_path(active).exists()
