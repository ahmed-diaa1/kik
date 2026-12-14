"""المهارات: قراءة، فهرس، تحميل، ومهارة صاحبه بتغلب."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from kik import skills as skills_mod
from kik.skills import SkillError, get_skill, index_text, load_skills, parse_skill


def write_skill(directory: Path, name: str, when: str = "لما يحتاجها") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.md"
    path.write_text(
        f"---\nname: {name}\ntitle: عنوان {name}\nwhen: {when}\n---\n\n# المحتوى\nخطوة واحدة.\n",
        encoding="utf-8",
    )
    return path


def test_parse_skill_reads_frontmatter(tmp_path):
    path = write_skill(tmp_path, "demo", "لما يسأل عن حاجة")
    skill = parse_skill(path)
    assert skill.name == "demo" and skill.title == "عنوان demo"
    assert skill.when == "لما يسأل عن حاجة"
    assert "خطوة واحدة" in skill.body


def test_parse_skill_without_header_fails(tmp_path):
    path = tmp_path / "bad.md"
    path.write_text("مفيش هيدر", encoding="utf-8")
    with pytest.raises(SkillError):
        parse_skill(path)


def test_load_skills_reads_repo_skills(settings, tmp_path):
    settings = replace(settings, repo_root=tmp_path)
    shipped = Path(settings.repo_root) / "skills"
    write_skill(shipped, "alpha")
    names = [skill.name for skill in load_skills(settings)]
    assert "alpha" in names


def test_personal_skill_overrides_shipped(settings, tmp_path):
    settings = replace(settings, repo_root=tmp_path)
    repo_skills = Path(settings.repo_root) / "skills"
    personal = Path(settings.data_dir) / "personal" / "skills"
    write_skill(repo_skills, "same")
    path = write_skill(personal, "same")
    path.write_text("---\nname: same\ntitle: نسختي\nwhen: دايماً\n---\n\n# بتاعي\n", encoding="utf-8")
    skill = get_skill(settings, "same")
    assert skill is not None and skill.source == "personal" and skill.title == "نسختي"


def test_index_text_lists_names_only(settings, tmp_path):
    settings = replace(settings, repo_root=tmp_path)
    write_skill(Path(settings.repo_root) / "skills", "beta")
    text = index_text(settings)
    assert "beta" in text and "load_skill" in text
    assert "خطوة واحدة" not in text  # المحتوى مش بيتحط في البرومبت


def test_unknown_skill_is_none(settings):
    assert get_skill(settings, "مش-موجودة") is None


def test_shipped_skills_load(settings):
    # المهارات اللي بتتوزع لازم تتقرا كلها من غير أخطاء
    shipped = Path("skills")
    assert shipped.exists()
    for path in shipped.glob("*.md"):
        if path.name.lower() == "readme.md":
            continue
        skill = parse_skill(path)
        assert skill.name and skill.body


def test_skill_tool_returns_body(settings, tmp_path):
    settings = replace(settings, repo_root=tmp_path)
    from kik.agent_factory import build_deps

    write_skill(Path(settings.repo_root) / "skills", "gamma")
    deps = build_deps(settings, with_scheduler=False)
    captured = {}

    class FakeAgent:
        def tool(self, func):
            captured[func.__name__] = func
            return func

    from kik.tools.skills_tools import register_skills_tools

    register_skills_tools(FakeAgent())

    from types import SimpleNamespace

    ctx = SimpleNamespace(deps=deps)
    body = captured["load_skill"](ctx, "gamma")
    assert "خطوة واحدة" in body
    missing = captured["load_skill"](ctx, "nope")
    assert "مفيش مهارة" in missing
