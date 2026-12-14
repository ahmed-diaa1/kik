"""تطوير النفس: اقتراح من هدف، بوابة الاختبارات، ومفيش تطبيق من غير موافقة."""
from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from kik.selfdev import propose_from_goal
from kik.selfdev.propose import SelfDevError, parse_patch


def fake_agent(payload: dict):
    class FakeAgent:
        def run_sync(self, prompt, deps=None):
            return SimpleNamespace(output=json.dumps(payload, ensure_ascii=False))

    return lambda: FakeAgent()


def gate(monkeypatch, ok: bool):
    import kik.selfdev.propose as propose

    monkeypatch.setattr(
        propose, "run_gate", lambda settings, proposal_id: SimpleNamespace(ok=ok, summary=lambda: "نجحت" if ok else "فشلت")
    )


def test_parse_patch_accepts_json():
    file, reason, content = parse_patch('{"file": "src/kik/tools/thing.py", "reason": "تحسين", "content": "NEW = 2"}')
    assert file == "src/kik/tools/thing.py" and content == "NEW = 2"


def test_parse_patch_handles_code_fence():
    raw = '```json\n{"file": "src/kik/tools/test_x.py", "reason": "تست", "content": "def test(): pass"}\n```'
    assert parse_patch(raw)[0] == "src/kik/tools/test_x.py"


def test_parse_patch_rejects_outside_scope():
    for path in ("run.py", "src/kik/runner.py", "tests/test_x.py"):
        with pytest.raises(SelfDevError):
            parse_patch(json.dumps({"file": path, "reason": "x", "content": "y"}))


def test_parse_patch_rejects_protected_paths():
    for path in ("prompts/identity.md", ".env", "data/personal/x.md", "skills/soc-lab.md"):
        with pytest.raises(SelfDevError):
            parse_patch(json.dumps({"file": path, "reason": "x", "content": "y"}))


def test_parse_patch_rejects_non_json():
    with pytest.raises(SelfDevError):
        parse_patch("هحاول أعدل الملف")


def test_proposal_created_and_gate_passes(settings, monkeypatch):
    gate(monkeypatch, True)
    proposal = propose_from_goal(
        settings,
        "حسّن الرسائل",
        build_agent=fake_agent({"file": "src/kik/tools/thing.py", "reason": "تحسين", "content": "NEW = 2\n"}),
    )
    assert proposal.proposal_id.startswith("edit")
    assert proposal.gate_passed is True
    assert "approve" in proposal.message()


def test_failed_gate_is_reported(settings, monkeypatch):
    gate(monkeypatch, False)
    proposal = propose_from_goal(
        settings,
        "اكسر حاجة",
        build_agent=fake_agent({"file": "src/kik/tools/thing.py", "reason": "تجربة", "content": "BROKEN =\n"}),
    )
    assert proposal.gate_passed is False and "فشل" in proposal.message()


def test_model_declines_means_no_proposal(settings):
    proposal = propose_from_goal(
        settings, "حاجة مش آمنة", build_agent=fake_agent({"file": "", "reason": "مش آمن", "content": ""})
    )
    assert proposal.proposal_id == "" and "مش آمن" in proposal.message()


def test_protected_target_gives_clear_message(settings):
    proposal = propose_from_goal(
        settings,
        "عدّل الشخصية",
        build_agent=fake_agent({"file": "prompts/identity.md", "reason": "x", "content": "y"}),
    )
    assert proposal.proposal_id == "" and "ممنوع" in proposal.message()


def test_nothing_applied_without_approve(settings, monkeypatch):
    gate(monkeypatch, True)
    repo_file = settings.repo_root / "src" / "kik" / "tools" / "thing.py"
    before = repo_file.read_text(encoding="utf-8") if repo_file.exists() else None
    propose_from_goal(
        settings,
        "حسّن",
        build_agent=fake_agent({"file": "src/kik/tools/thing.py", "reason": "تحسين", "content": "NEW = 3\n"}),
    )
    after = repo_file.read_text(encoding="utf-8") if repo_file.exists() else None
    assert before == after
