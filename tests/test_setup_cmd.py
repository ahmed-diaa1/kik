"""أمر التسطيب: فحص، خطة، .env، ورسالة الخطوات."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from kik import setup_cmd


def test_python_check_passes_on_current():
    ok, message = setup_cmd.check_python((3, 12, 1))
    assert ok and "3.12.1" in message


def test_python_check_rejects_old():
    ok, message = setup_cmd.check_python((3, 8, 10))
    assert ok is False and "3.10" in message


def test_module_aliases_cover_pypi_names():
    assert setup_cmd.MODULE_ALIASES["python-telegram-bot"] == "telegram"
    assert setup_cmd.MODULE_ALIASES["python-docx"] == "docx"
    assert setup_cmd.MODULE_ALIASES["opencv-python"] == "cv2"


def test_missing_requirements_uses_aliases(tmp_path):
    # python-telegram-bot بيتستورد باسم telegram، فمينفعش يتقال ناقص لمجرد إن الاسم مختلف
    req = tmp_path / "requirements.txt"
    req.write_text("python-telegram-bot==22.8\n", encoding="utf-8")
    import sys

    sys.modules.setdefault("telegram", __import__("types").ModuleType("telegram"))
    assert setup_cmd.missing_requirements(req) == []


def test_plan_lists_steps(settings):
    plan = setup_cmd.build_plan(Path(settings.repo_root), want_groups=[])
    assert plan.steps
    assert any("بايثون" in step for step in plan.steps)


def test_plan_detects_missing_base_requirements(tmp_path):
    (tmp_path / "requirements.txt").write_text("definitely-not-installed-pkg==1.0\n", encoding="utf-8")
    plan = setup_cmd.build_plan(tmp_path, want_groups=[])
    assert "requirements.txt" in plan.installs


def test_plan_skips_optional_when_not_wanted(tmp_path):
    (tmp_path / "requirements.txt").write_text("", encoding="utf-8")
    (tmp_path / "requirements-stt.txt").write_text("faster-whisper\n", encoding="utf-8")
    plan = setup_cmd.build_plan(tmp_path, want_groups=[])
    assert plan.installs == []


def test_mask_hides_secret():
    masked = setup_cmd.mask("123456789:ABCDEFGHIJKLMNOP")
    assert masked.endswith("MNOP") and "ABCDEFG" not in masked
    assert setup_cmd.mask("") == "(فاضي)"
    assert set(setup_cmd.mask("abc")) == {"*"}


def test_env_content_replaces_and_appends():
    base = "AGENT_MODEL=stub\nTELEGRAM_BOT_TOKEN=\nOWNER_TELEGRAM_ID=\n"
    content = setup_cmd.env_content(
        base,
        model="google:gemini-flash-latest",
        key_name="GEMINI_API_KEY",
        key_value="secret-value",
        bot_token="token-123",
        owner_id="555",
    )
    assert "AGENT_MODEL=google:gemini-flash-latest" in content
    assert "TELEGRAM_BOT_TOKEN=token-123" in content
    assert "OWNER_TELEGRAM_ID=555" in content
    assert "GEMINI_API_KEY=secret-value" in content


def test_env_content_keeps_comments():
    base = "# تعليق\nAGENT_MODEL=stub\n"
    content = setup_cmd.env_content(base, model="ollama:qwen2.5:3b")
    assert content.startswith("# تعليق")
    assert "AGENT_MODEL=ollama:qwen2.5:3b" in content


def test_ask_secret_returns_empty_without_terminal(monkeypatch):
    import getpass

    def boom(_label):
        raise EOFError

    monkeypatch.setattr(getpass, "getpass", boom)
    assert setup_cmd.ask_secret("مفتاح: ") == ""


def test_write_env_sets_file(tmp_path):
    target = tmp_path / ".env"
    setup_cmd.write_env(target, "A=1\n")
    assert target.read_text(encoding="utf-8") == "A=1\n"


def test_run_install_no_files():
    ok, log = setup_cmd.run_install(Path("."), [])
    assert ok and log == []


def test_run_install_uses_runner(tmp_path):
    (tmp_path / "requirements.txt").write_text("x\n", encoding="utf-8")
    calls = []

    class Result:
        returncode = 0
        stderr = ""

    def fake_runner(command, **kwargs):
        calls.append(command)
        return Result()

    ok, log = setup_cmd.run_install(tmp_path, ["requirements.txt"], runner=fake_runner)
    assert ok is True and calls and log


def test_run_install_reports_failure(tmp_path):
    (tmp_path / "requirements.txt").write_text("x\n", encoding="utf-8")

    class Result:
        returncode = 1
        stderr = "network error"

    ok, log = setup_cmd.run_install(tmp_path, ["requirements.txt"], runner=lambda *a, **k: Result())
    assert ok is False and any("network error" in line for line in log)


def test_telegram_steps_mentions_botfather():
    text = setup_cmd.telegram_steps("555")
    assert "BotFather" in text and "555" in text and "run.py bot" in text


def test_first_tries_are_concrete():
    text = setup_cmd.first_tries()
    assert "علمني" in text and "PDF" in text


def test_cli_setup_non_interactive(settings, tmp_path, capsys):
    from kik.cli import cmd_setup

    (tmp_path / ".env.example").write_text("AGENT_MODEL=stub\nTELEGRAM_BOT_TOKEN=\n", encoding="utf-8")
    (tmp_path / "requirements.txt").write_text("", encoding="utf-8")
    active = replace(settings, repo_root=tmp_path)
    assert cmd_setup(active, assume_yes=True, groups="") == 0
    out = capsys.readouterr().out
    assert "فحص الجهاز" in out and "BotFather" in out
    assert (tmp_path / ".env").exists()
