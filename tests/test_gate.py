from __future__ import annotations

from dataclasses import replace

import pytest

from kik.db import Database
from kik.selfdev import approve, create_proposal, run_gate
from kik.selfdev.protected import check_editable, scan_new_tokens


@pytest.fixture
def fake_repo(tmp_path):
    """ريبو صغير: بوابة الاختبارات بتشتغل عليه من غير ما تلف على نفسها."""
    repo = tmp_path / "repo"
    (repo / "prompts").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "src").mkdir()
    (repo / "src" / "example.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "prompts" / "system.md").write_text("برومبت أصلي\n", encoding="utf-8")
    (repo / "tests" / "test_ok.py").write_text(
        "def test_ok():\n    assert True\n", encoding="utf-8"
    )
    (repo / "run.py").write_text("print('smoke ok')\n", encoding="utf-8")
    (repo / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n', encoding="utf-8"
    )
    return repo


@pytest.fixture
def fake_settings(settings, fake_repo):
    return replace(settings, repo_root=fake_repo)


def test_check_editable_allows_tools_and_prompts():
    assert check_editable("src/kik/tools/new_tool.py") is None
    assert check_editable("prompts/system.md") is None


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        "src/kik/selfdev/gate.py",
        "src/kik/config.py",
        "src/kik/telegram_bot.py",
        "tests/test_gate.py",
        "requirements.txt",
        "run.py",
    ],
)
def test_check_editable_blocks_protected(path):
    assert check_editable(path) is not None


def test_check_editable_blocks_outside_scope():
    assert check_editable("src/kik/memory.py") is not None


def test_scan_flags_new_dangerous_line():
    old = "x = 1\n"
    new = "x = 1\nimport subprocess\n"
    violations = scan_new_tokens("src/kik/tools/x.py", old, new)
    assert violations and "subprocess" in violations[0]


def test_scan_ignores_existing_lines():
    old = "import os\n"
    assert scan_new_tokens("src/kik/tools/x.py", old, old) == []


def test_create_proposal_rejects_protected(fake_settings):
    proposal_id, error = create_proposal(
        fake_settings, "محاولة تعديل محظورة", {"src/kik/config.py": "x"}
    )
    assert proposal_id is None and error


def test_gate_passes_good_edit(fake_settings):
    proposal_id, error = create_proposal(
        fake_settings, "سطر زيادة", {"prompts/system.md": "برومبت أصلي\nسطر جديد\n"}
    )
    assert error == ""
    result = run_gate(fake_settings, proposal_id)
    assert result.ok, result.summary()
    db = Database(fake_settings.db_path)
    assert db.get_proposal(proposal_id)["status"] == "passed"


def test_gate_blocks_dangerous_edit(fake_settings):
    proposal_id, _ = create_proposal(
        fake_settings,
        "أداة بتشغل أوامر",
        {"src/kik/tools/bad.py": "import subprocess\n\ndef run():\n    return 1\n"},
    )
    result = run_gate(fake_settings, proposal_id)
    assert not result.ok
    assert "subprocess" in result.summary()


def test_gate_fails_when_tests_break(fake_settings, fake_repo):
    proposal_id, _ = create_proposal(
        fake_settings, "كسر الاختبارات", {"src/kik/tools/broken.py": "def broken(:\n"}
    )
    result = run_gate(fake_settings, proposal_id)
    assert not result.ok


def test_approve_requires_passed(fake_settings):
    proposal_id, _ = create_proposal(
        fake_settings, "لسه متجربش", {"prompts/system.md": "نسخة جديدة\n"}
    )
    ok, message = approve(fake_settings, proposal_id)
    assert not ok and "البوابة" in message


def test_approve_applies_after_pass(fake_settings, fake_repo):
    proposal_id, _ = create_proposal(
        fake_settings, "تعديل مقبول", {"prompts/system.md": "برومبت أصلي\nسطر جديد\n"}
    )
    assert run_gate(fake_settings, proposal_id).ok
    ok, message = approve(fake_settings, proposal_id)
    assert ok
    assert "سطر جديد" in (fake_repo / "prompts" / "system.md").read_text(encoding="utf-8")
