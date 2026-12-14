"""حدود التحكم في الأجهزة: الصدق قبل القدرة."""
from __future__ import annotations

from kik.device_control import CAPABILITIES, can_control, format_capabilities


def test_capabilities_list_covers_main_targets():
    targets = " ".join(item.target for item in CAPABILITIES)
    for needle in ("اللابتوب", "أندرويد", "آيفون", "تليجرام"):
        assert needle in targets


def test_iphone_is_impossible_and_said_plainly():
    ok, message = can_control("الآيفون")
    assert ok is False
    assert "مستحيل" in message or "مش ممكن" in message


def test_iphone_english_also():
    ok, message = can_control("iphone")
    assert ok is False and "مفيش API" in message


def test_android_is_not_claimed():
    ok, message = can_control("أندرويد")
    assert ok is False and "ADB" in message


def test_laptop_commands_are_refused():
    ok, message = can_control("لابتوب")
    assert ok is False and ("تيرمنال" in message or "مفيش" in message)


def test_unknown_target_returns_full_list():
    ok, message = can_control("تلاجة")
    assert ok is False and "اللي أقدر أعمله" in message


def test_format_marks_possible_and_impossible():
    text = format_capabilities()
    assert "[ينفع]" in text and "[مش ينفع]" in text
    assert "آيفون" in text


def test_tools(settings, call_tool):
    caps = call_tool("device_capabilities")
    assert "الآيفون" in caps
    answer = call_tool("can_i_control", device="الآيفون")
    assert "مستحيل" in answer or "مش ممكن" in answer


def test_prompt_has_device_boundary(settings):
    from types import SimpleNamespace

    from kik.agent_factory import build_deps, build_instructions

    deps = build_deps(settings, with_scheduler=False)
    text = build_instructions(SimpleNamespace(deps=deps))
    assert "حدود التحكم في الأجهزة" in text
    assert "مستحيل" in text
