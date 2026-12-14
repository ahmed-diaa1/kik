"""ملف المهنة وقاعدة العمق: مفيش مهنة مفروضة، والعمق الأول."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

from kik.profession import (
    ARCHETYPES,
    Profession,
    depth_mode,
    depth_rules,
    format_profile,
    load,
    profile_path,
    save,
    update,
)


def test_profile_starts_empty_and_lives_in_data(settings):
    profession = load(settings)
    assert profession.known is False
    assert "data" in str(profile_path(settings))


def test_format_profile_asks_instead_of_assuming(settings):
    text = format_profile(settings)
    assert "معرفش مهنتك" in text


def test_update_saves_and_keeps_other_fields(settings):
    update(settings, role="مهندس مدني", domain="إنشاءات")
    update(settings, level="خبير")
    profession = load(settings)
    assert profession.role == "مهندس مدني"
    assert profession.domain == "إنشاءات"
    assert profession.level == "خبير"


def test_tools_list_split_from_text(settings):
    profession = update(settings, role="محاسب", tools="Excel, ERP , تقارير")
    assert profession.tools == ["Excel", "ERP", "تقارير"]


def test_save_and_load_roundtrip(settings):
    save(settings, Profession(role="طبيب", domain="أطفال", archetype="medicine"))
    loaded = load(settings)
    assert loaded.role == "طبيب" and loaded.archetype == "medicine"


def test_broken_json_falls_back_to_empty(settings):
    path = profile_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{مكسور", encoding="utf-8")
    assert load(settings).known is False


def test_depth_default_is_deep(settings):
    assert depth_mode(settings) == "deep"


def test_depth_mode_validates(settings):
    assert depth_mode(replace(settings, answer_depth="brief")) == "brief"
    assert depth_mode(replace(settings, answer_depth="مش معروف")) == "deep"


def test_depth_rules_require_depth_first(settings):
    text = depth_rules(settings)
    assert "عمق الإجابة" in text
    assert "ممنوع مقدمة" in text


def test_depth_rules_mention_profession_when_known(settings):
    update(settings, role="مهندس", domain="ميكانيكا", archetype="engineering", level="خبير")
    text = depth_rules(settings)
    assert "مهندس" in text and "ميكانيكا" in text


def test_depth_rules_say_do_not_assume_without_profile(settings):
    assert "متفترضش" in depth_rules(settings)


def test_brief_mode_changes_rules(settings):
    text = depth_rules(replace(settings, answer_depth="brief"))
    assert "قصيرة" in text


def test_archetypes_are_generic():
    for name, data in ARCHETYPES.items():
        assert data["title"] and data["focus"]
        assert not any(char.isdigit() for char in data["title"])


def test_tools(settings, call_tool):
    assert "معرفش مهنتك" in call_tool("my_profession")
    answer = call_tool("set_my_profession", role="مهندس مدني", domain="إنشاءات", level="خبير")
    assert "اتسجل" in answer
    assert "إنشاءات" in call_tool("my_profession")


def test_cli_profession(settings, capsys):
    from kik.cli import cmd_profession

    assert cmd_profession(settings, "set", "محاسب", "مالية") == 0
    assert "محاسب" in capsys.readouterr().out
    assert cmd_profession(settings, "show") == 0
    assert cmd_profession(settings, "set") == 2


def test_prompt_carries_depth_rules(settings):
    from kik.agent_factory import build_deps, build_instructions

    deps = build_deps(settings, with_scheduler=False)
    text = build_instructions(SimpleNamespace(deps=deps))
    assert "عمق الإجابة" in text
