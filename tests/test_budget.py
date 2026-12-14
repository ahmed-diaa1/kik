"""ميزانية التوكنز: القص بعدد توكنز، والتقدير لما المكتبة مش موجودة."""
from __future__ import annotations

import pytest

from kik import budget


def test_count_tokens_is_positive():
    assert budget.count_tokens("أهلاً يا صاحب الحساب") > 0
    assert budget.count_tokens("") == 0


def test_short_text_fits():
    assert budget.fits("سؤال قصير", limit=100) is True


def test_long_text_trimmed_to_limit():
    text = "كلمة " * 5000
    trimmed = budget.trim(text, limit=50)
    assert budget.count_tokens(trimmed) <= 50
    assert trimmed


def test_trim_keeps_the_end():
    text = "قديم " * 500 + "آخر جملة مهمة"
    trimmed = budget.trim(text, limit=40)
    assert "آخر جملة" in trimmed


def test_trim_lines_keeps_newest():
    lines = [f"سطر {index}" for index in range(50)]
    kept = budget.trim_lines(lines, limit=20)
    assert kept and kept[-1] == "سطر 49"
    assert len(kept) < len(lines)


def test_estimate_backend_without_tiktoken(monkeypatch):
    monkeypatch.setattr(budget, "_ENCODER", False)
    assert budget.backend() == "estimate"
    assert budget.count_tokens("أربعة حروف لكل توكن تقريباً") >= 1
    assert budget.fits("نص", limit=10)


def test_backend_reports_tiktoken_when_available():
    assert budget.backend() in {"tiktoken", "estimate"}


def test_trim_with_zero_limit_returns_empty():
    assert budget.trim("أي نص", limit=0) == ""
