from __future__ import annotations

from pathlib import Path

import pytest

from kik.db import Database
from kik.owner_voice import OwnerVoice, recent_user_messages


@pytest.fixture
def voice(settings):
    return OwnerVoice(settings.repo_root, settings.self_dir)


def test_shipped_template_is_empty(voice):
    """النسخة اللي بتتوزع مافيهاش أسلوب حد: القالب فاضي ومعلّم كده."""
    assert voice.state == "empty"
    assert "فاضي" in voice.baseline()


def test_personal_voice_is_built_from_messages(settings):
    from kik.personalise import build_voice, voice_path

    ok, message = build_voice(
        settings,
        ["عايز الفيديو ده", "تمام", "بص على الحاجة دي بسرعة", "لا مش كده، اعملها من الأول"],
    )
    assert ok, message
    assert voice_path(settings).exists()
    built = OwnerVoice(settings.repo_root, settings.self_dir)
    assert built.state == "built"
    assert "اتبنى من رسايله" in built.for_prompt()


def test_for_prompt_without_profile_says_so(voice):
    assert "مفيش وصف" in voice.for_prompt() or voice.state == "empty"


def test_append_note_and_prompt(voice):
    path = voice.append_note("بيستخدم كلمة عايز بمعنى عايز أعمل كذا، مش بمعنى الرغبة")
    assert path.exists()
    assert "ملاحظات على صوت صاحبي" in path.read_text(encoding="utf-8")
    prompt = voice.for_prompt()
    assert "ملاحظات اتضافت بعدين" in prompt
    assert "بيستخدم كلمة عايز" in prompt


def test_append_note_too_short(voice):
    with pytest.raises(ValueError):
        voice.append_note("لأ")


def test_stats(voice):
    voice.append_note("بيسأل من غير علامة استفهام")
    stats = voice.stats()
    assert stats["version"] == "empty"  # القالب اللي بيتوزع فاضي
    assert stats["baseline_chars"] > 0
    assert stats["notes"] == 1


def test_recent_user_messages_extracts_only_user_turns(settings):
    from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart

    db = Database(settings.db_path)
    db.init()
    db.save_history(
        "chat-x",
        [
            ModelRequest(parts=[UserPromptPart(content="أول رسالة")]),
            ModelResponse(parts=[TextPart("رد الوكيل")]),
            ModelRequest(parts=[UserPromptPart(content="تاني رسالة")]),
        ],
    )
    rows = recent_user_messages(db, "chat-x")
    assert rows == ["أول رسالة", "تاني رسالة"]


def test_recent_user_messages_limit(settings):
    from pydantic_ai.messages import ModelRequest, UserPromptPart

    db = Database(settings.db_path)
    db.init()
    db.save_history(
        "chat-y",
        [ModelRequest(parts=[UserPromptPart(content=f"رسالة {i}")]) for i in range(10)],
    )
    assert len(recent_user_messages(db, "chat-y", limit=3)) == 3


def test_recent_user_messages_empty(settings):
    db = Database(settings.db_path)
    db.init()
    assert recent_user_messages(db, "nope") == []


def test_voice_tools(call_tool, settings):
    text = call_tool("recent_user_messages", limit=5)
    assert isinstance(text, str)

    saved = call_tool("learn_style", note="بيكتب بالسمع وبيختصر، مش بيمدح كتير")
    assert "اتسجلت" in saved
    notes = (settings.self_dir / "owner_voice_notes.md").read_text(encoding="utf-8")
    assert "بيكتب بالسمع" in notes


def test_learn_style_rejects_short_note(call_tool):
    assert "مش قادر" in call_tool("learn_style", note="لأ")


def test_voice_files_are_protected():
    from kik.selfdev.protected import check_editable

    assert check_editable("prompts/owner_voice.md") is not None
    assert check_editable("src/kik/owner_voice.py") is not None
    assert check_editable("src/kik/tools/voice_tools.py") is not None


def test_instructions_include_voice_and_identity(settings):
    from pydantic_ai import RunContext

    from kik.agent_factory import build_deps, build_instructions

    deps = build_deps(settings, with_scheduler=False)
    ctx = RunContext(deps=deps, model=None, usage=None)  # type: ignore[arg-type]
    text = build_instructions(ctx)
    assert "مين أنا" in text  # من identity.md
    assert "ملفي عن نفسي" in text
    assert "صوت صاحبي" in text  # القسم موجود، حتى لو الوصف لسه فاضي
