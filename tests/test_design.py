"""DESIGN.md: قراءة، فحص، تحميل، وربطه بالمهارات والبرومبت."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from kik import design as design_mod
from kik.design import (
    DesignError,
    check,
    contrast_ratio,
    design_path,
    format_design,
    index_text,
    load_design,
    parse_design,
    parse_design_text,
    resolve_ref,
    style_brief,
)

SAMPLE = """---
version: alpha
name: Demo Brand
colors:
  primary: "#0A0E13"
  neutral: "#F2F4F7"
typography:
  body:
    fontFamily: Cairo
    fontSize: 18px
spacing:
  md: 24px
---

## Overview

هوية تجربة.

## Voice & Content Strategy

كلام بالمصري.
"""


def write_design(directory: Path, text: str = SAMPLE) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "DESIGN.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_parse_front_matter_tokens(tmp_path):
    design = parse_design(write_design(tmp_path))
    assert design.name == "Demo Brand"
    assert design.tokens["colors"]["primary"] == "#0A0E13"
    assert design.tokens["typography"]["body"]["fontFamily"] == "Cairo"


def test_parse_interleaved_yaml_blocks(tmp_path):
    text = """---
name: Blocks
---

## Colors

```yaml
colors:
  primary: "#111111"
```

## Typography

```yaml
typography:
  body:
    fontFamily: Cairo
```
"""
    design = parse_design_text(text)
    assert design.tokens["colors"]["primary"] == "#111111"
    assert design.tokens["typography"]["body"]["fontFamily"] == "Cairo"


def test_duplicate_top_key_raises(tmp_path):
    text = """---
name: Twice
colors:
  primary: "#111111"
---

## Colors

```yaml
colors:
  secondary: "#222222"
```
"""
    with pytest.raises(DesignError):
        parse_design_text(text)


def test_missing_name_raises():
    with pytest.raises(DesignError):
        parse_design_text("---\ncolors:\n  primary: '#111111'\n---\n\n## Overview\nنص\n")


def test_empty_file_raises():
    with pytest.raises(DesignError):
        parse_design_text("   ")


def test_bad_yaml_raises():
    with pytest.raises(DesignError):
        parse_design_text("---\nname: [\n---\n\n## Overview\nنص\n")


def test_only_metadata_is_not_a_design():
    with pytest.raises(DesignError):
        parse_design_text("---\nname: Empty\n---\n\n## Overview\nنص\n")


def test_sections_parsed_and_yaml_stripped(tmp_path):
    design = parse_design(write_design(tmp_path))
    titles = [title for title, _ in design.sections]
    assert titles == ["Overview", "Voice & Content Strategy"]
    assert "primary" not in design.section("Overview")


def test_unknown_keys_reported(tmp_path):
    text = SAMPLE.replace("spacing:", "brand-notes:\n  mood: quiet\nspacing:")
    design = parse_design_text(text)
    assert "brand-notes" in design.unknown_keys


def test_personal_design_overrides_shipped(settings, tmp_path):
    settings = replace(settings, repo_root=tmp_path)
    write_design(Path(settings.repo_root) / "design")
    personal = Path(settings.data_dir) / "personal" / "design"
    write_design(personal, SAMPLE.replace("Demo Brand", "My Brand"))
    design = load_design(settings)
    assert design is not None
    assert design.name == "My Brand"
    assert design.source == "personal"


def test_load_design_none_when_absent(settings, tmp_path):
    settings = replace(settings, repo_root=tmp_path)
    assert load_design(settings) is None
    assert design_path(settings) is None


def test_design_path_prefers_personal(settings, tmp_path):
    settings = replace(settings, repo_root=tmp_path)
    shipped = write_design(Path(settings.repo_root) / "design")
    assert design_path(settings) == shipped


def test_check_flags_missing_primary():
    design = parse_design_text(SAMPLE.replace('  primary: "#0A0E13"\n', ""))
    errors = [item for item in check(design) if item.severity == "error"]
    assert any("primary" in item.path for item in errors)


def test_check_flags_bad_hex():
    design = parse_design_text(SAMPLE.replace('"#0A0E13"', '"#12"'))
    errors = [item for item in check(design) if item.severity == "error"]
    assert any("colors.primary" == item.path for item in errors)


def test_check_flags_missing_voice():
    text = SAMPLE.split("## Voice & Content Strategy")[0]
    design = parse_design_text(text)
    warnings = [item for item in check(design) if item.severity == "warning"]
    assert any("الصوت" in item.message for item in warnings)


def test_check_flags_low_contrast():
    fence = "`" * 3
    text = (
        SAMPLE
        + "\n## Components\n\n"
        + fence
        + "yaml\ncomponents:\n  card:\n"
        + '    backgroundColor: "{colors.primary}"\n'
        + '    textColor: "{colors.primary}"\n'
        + fence
        + "\n"
    )
    design = parse_design_text(text)
    warnings = [item for item in check(design) if item.severity == "warning"]
    assert any("تباين" in item.message for item in warnings)


def test_check_passes_shipped_design(settings):
    design = load_design(settings)
    assert design is not None and design.name == "AD-ATAK"
    errors = [item for item in check(design) if item.severity == "error"]
    assert errors == []


def test_shipped_design_has_voice_rules(settings):
    design = load_design(settings)
    assert design is not None
    voice = design.section("Voice & Content Strategy")
    assert "عامي" in voice and "الهوك" in voice


def test_contrast_ratio_math():
    assert contrast_ratio("#000000", "#FFFFFF") == 21.0
    assert contrast_ratio("not-a-color", "#FFFFFF") is None


def test_resolve_ref_nested():
    design = parse_design_text(
        SAMPLE.replace('  neutral: "#F2F4F7"', '  neutral: "#F2F4F7"\n  dark:\n    surface: "#0A0E13"')
    )
    assert resolve_ref(design, "{colors.dark.surface}") == "#0A0E13"
    assert resolve_ref(design, "{colors.missing}") is None
    assert resolve_ref(design, "#ABCDEF") == "#ABCDEF"


def test_index_text_points_at_tool_without_body(settings):
    text = index_text(settings)
    assert "DESIGN.md" in text and "load_design" in text
    assert "الهوك" not in text  # نص الملف مش بيتحط في البرومبت


def test_index_text_empty_without_file(settings, tmp_path):
    settings = replace(settings, repo_root=tmp_path)
    assert index_text(settings) == ""


def test_style_brief_has_colors_and_fonts(settings):
    design = load_design(settings)
    brief = style_brief(design)
    assert "#0A0E13" in brief and "Cairo" in brief


def test_format_design_contains_sections(settings):
    text = format_design(load_design(settings))
    assert "## التوكنز" in text and "## Voice & Content Strategy" in text


def test_load_design_tool_returns_spec(settings, tmp_path):
    from kik.agent_factory import build_deps

    settings = replace(settings, repo_root=tmp_path)
    write_design(Path(settings.repo_root) / "design")
    deps = build_deps(settings, with_scheduler=False)
    captured = {}

    class FakeAgent:
        def tool(self, func):
            captured[func.__name__] = func
            return func

    from kik.tools.design_tools import register_design_tools

    register_design_tools(FakeAgent())
    body = captured["load_design"](SimpleNamespace(deps=deps))
    assert "Demo Brand" in body and "Cairo" in body


def test_load_design_tool_without_file(settings, tmp_path):
    from kik.agent_factory import build_deps

    settings = replace(settings, repo_root=tmp_path)
    deps = build_deps(settings, with_scheduler=False)
    captured = {}

    class FakeAgent:
        def tool(self, func):
            captured[func.__name__] = func
            return func

    from kik.tools.design_tools import register_design_tools

    register_design_tools(FakeAgent())
    message = captured["load_design"](SimpleNamespace(deps=deps))
    assert "مفيش DESIGN.md" in message


def test_instructions_include_design_block(settings):
    from kik.agent_factory import build_deps, build_instructions

    deps = build_deps(settings, with_scheduler=False)
    text = build_instructions(SimpleNamespace(deps=deps))
    assert "DESIGN.md" in text and "load_design" in text


def test_cli_check_and_path(settings, capsys):
    from kik.cli import cmd_design

    assert cmd_design(settings, "check") == 0
    assert cmd_design(settings, "path") == 0
    out = capsys.readouterr().out
    assert "DESIGN.md" in out


def test_cli_check_fails_on_error(settings, tmp_path, capsys):
    from kik.cli import cmd_design

    settings = replace(settings, repo_root=tmp_path)
    write_design(Path(settings.repo_root) / "design", SAMPLE.replace('"#0A0E13"', '"#12"'))
    assert cmd_design(settings, "check") == 1
    assert "خطأ" in capsys.readouterr().out


def test_cli_without_design_file(settings, tmp_path, capsys):
    from kik.cli import cmd_design

    settings = replace(settings, repo_root=tmp_path)
    assert cmd_design(settings, "show") == 1
    assert "مفيش DESIGN.md" in capsys.readouterr().out
