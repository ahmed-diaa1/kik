"""التعليم من الصفر: ترتيب، تحقق، وتقدم محفوظ."""
from __future__ import annotations

import json

import pytest

from kik.teach import (
    MAX_STEPS,
    build_course,
    complete_step,
    format_course,
    format_topics,
    store,
)

STEPS = [
    {"title": "الأساسيات", "objective": "يعرف يعني إيه شبكة", "check": "يعرّف الشبكة بكلامه"},
    {"title": "العنوان", "objective": "يفهم IP", "requires": 1, "check": "يقول إيه الفرق بين IP وMAC"},
    {"title": "التوجيه", "objective": "يفهم الراوتر", "requires": 2, "check": "يشرح إزاي الحزمة توصل"},
]


def test_build_course_requires_topic_and_steps():
    with pytest.raises(ValueError):
        build_course("", STEPS)
    with pytest.raises(ValueError):
        build_course("شبكات", [])


def test_step_without_objective_rejected():
    with pytest.raises(ValueError):
        build_course("شبكات", [{"title": "بلا هدف"}])


def test_course_stores_and_reads_back(settings):
    course = build_course("شبكات", STEPS, goal="أفهم الشبكات", level="zero")
    store(settings).save(course)
    loaded = store(settings).get("شبكات")
    assert loaded is not None and len(loaded.steps) == 3
    assert loaded.steps[1].requires == 1
    assert loaded.goal == "أفهم الشبكات"


def test_next_step_is_first_unfinished(settings):
    course = build_course("شبكات", STEPS)
    store(settings).save(course)
    assert course.next_step.index == 1


def test_cannot_skip_ahead(settings):
    store(settings).save(build_course("شبكات", STEPS))
    ok, message = complete_step(settings, "شبكات", 3)
    assert ok is False and "الترتيب" in message


def test_complete_in_order(settings):
    store(settings).save(build_course("شبكات", STEPS))
    ok, message = complete_step(settings, "شبكات", 1, note="فهمها")
    assert ok is True and "1/3" in message
    ok, message = complete_step(settings, "شبكات", 2)
    assert ok is True and "الجاي: 3" in message


def test_unknown_topic_and_step(settings):
    store(settings).save(build_course("شبكات", STEPS))
    assert complete_step(settings, "طبخ", 1)[0] is False
    assert complete_step(settings, "شبكات", 99)[0] is False


def test_progress_and_format(settings):
    store(settings).save(build_course("شبكات", STEPS, goal="أفهم"))
    complete_step(settings, "شبكات", 1)
    course = store(settings).get("شبكات")
    assert course.progress() == (1, 3)
    text = format_course(course)
    assert "التقدم: 1/3" in text and "سؤال التحقق" in text


def test_finished_course_says_so(settings):
    store(settings).save(build_course("شبكات", STEPS))
    for index in (1, 2, 3):
        complete_step(settings, "شبكات", index)
    text = format_course(store(settings).get("شبكات"))
    assert "خلصت الخطة" in text


def test_steps_are_capped():
    many = [{"title": f"درس {index}", "objective": "هدف"} for index in range(MAX_STEPS + 10)]
    assert len(build_course("طويل", many).steps) == MAX_STEPS


def test_format_topics(settings):
    assert "مفيش خطط" in format_topics(settings)
    store(settings).save(build_course("شبكات", STEPS))
    assert "شبكات" in format_topics(settings)


def test_tools_roundtrip(settings, call_tool):
    answer = call_tool("teach_plan", topic="شبكات", steps_json=json.dumps(STEPS, ensure_ascii=False))
    assert "خطة شبكات" in answer
    assert "التقدم: 0/3" in call_tool("teach_progress", topic="شبكات")
    assert "تمام" in call_tool("teach_complete", topic="شبكات", index=1)
    assert "شبكات" in call_tool("teach_list")


def test_teach_plan_rejects_bad_json(settings, call_tool):
    assert "JSON" in call_tool("teach_plan", topic="س", steps_json="{مكسور")


def test_cli_teach(settings, capsys):
    from kik.cli import cmd_teach

    store(settings).save(build_course("شبكات", STEPS))
    assert cmd_teach(settings, "list") == 0
    assert "شبكات" in capsys.readouterr().out
    assert cmd_teach(settings, "show", "شبكات") == 0
    assert "التقدم" in capsys.readouterr().out
    assert cmd_teach(settings, "done", "شبكات", "1") == 0
    assert cmd_teach(settings, "show") == 2


def test_prompt_has_teach_rules(settings):
    from types import SimpleNamespace

    from kik.agent_factory import build_deps, build_instructions

    deps = build_deps(settings, with_scheduler=False)
    text = build_instructions(SimpleNamespace(deps=deps))
    assert "التعليم من الصفر" in text
