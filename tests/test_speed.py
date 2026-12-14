"""السرعة: سؤال بسيط ياخد موديل صغير وأدوات أقل."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

from kik.speed import fast_model, is_simple, pick_model, tool_profile


def test_short_question_is_simple():
    assert is_simple("يعني إيه subnetting؟") is True


def test_tool_words_are_not_simple():
    for text in ("ابعتلي الملف", "فكرني بمحاضرة بكرة", "لخص الـPDF", "احجز لي طاولة"):
        assert is_simple(text) is False, text


def test_long_text_is_not_simple():
    assert is_simple("كلمة " * 60) is False


def test_code_block_is_not_simple():
    assert is_simple("```print(1)```") is False


def test_empty_is_not_simple():
    assert is_simple("   ") is False


def test_fast_model_off_by_default(settings):
    assert fast_model(settings) == ""
    assert pick_model(settings, "يعني إيه DNS؟") is None


def test_fast_model_used_for_simple_question(settings):
    active = replace(settings, fast_model="google:gemini-flash-latest")
    assert pick_model(active, "يعني إيه DNS؟") == "google:gemini-flash-latest"
    assert pick_model(active, "ابعتلي الملف") is None


def test_router_wins_when_enabled(settings):
    active = replace(settings, fast_model="small:model", router_enabled=True)
    assert pick_model(active, "سؤال قصير") is None


def test_tool_profile():
    assert tool_profile("يعني إيه DNS؟") == "chat"
    assert tool_profile("ابعتلي الملف") == "full"


def test_build_agent_for_picks_profile(settings):
    from kik.agent_factory import build_agent_for

    agent = build_agent_for(settings, "يعني إيه DNS؟")
    assert agent is not None
    # نفس السؤال بيرجع نفس الوكيل (كاش)، وسؤال تاني بياخد وكيل تاني
    assert build_agent_for(settings, "يعني إيه DNS؟") is agent


def test_stream_turn_falls_back_without_support(settings):
    from kik.runner import stream_turn

    class NoStream:
        pass

    assert stream_turn(NoStream(), object(), "سؤال") is None


def test_stream_turn_emits_chunks(settings):
    from kik.runner import stream_turn

    chunks = []

    class FakeStream:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def stream_text(self, delta=False):
            for piece in ("أهلاً ", "يا ", "صاحبي"):
                yield piece

    class FakeAgent:
        def run_stream_sync(self, text, deps=None):
            return FakeStream()

    result = stream_turn(FakeAgent(), object(), "سؤال", on_chunk=chunks.append)
    assert chunks == ["أهلاً ", "يا ", "صاحبي"]
    assert result is not None
