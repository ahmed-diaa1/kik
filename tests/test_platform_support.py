"""اختبارات دعم الأنظمة: كشف، أوامر تسطيب لكل نظام، وdoctor بيتكلم صح."""
from __future__ import annotations

from kik.platform_support import SUPPORTED, check, detect, format_check, hints, python_launcher


def test_detect_returns_supported():
    info = detect()
    assert info.system in SUPPORTED
    assert info.python.count(".") >= 1


def test_hints_per_platform():
    assert "apt" in hints("linux")["ffmpeg"]
    assert "brew" in hints("macos")["ffmpeg"]
    assert "winget" in hints("windows")["ffmpeg"]


def test_linux_hints_mention_arabic_fonts():
    assert "fonts" in hints("linux")["fonts"] or "خطوط" in hints("linux")["fonts"]


def test_check_has_platform_rows():
    rows = check()
    names = [row[0] for row in rows]
    assert "النظام" in names
    assert "ffmpeg" in names
    assert any("خط" in name for name in names)


def test_format_check_is_readable():
    text = format_check("linux")
    assert "النظام - linux" in text or "النظام -" in text
    assert "[--]" in text or "[OK]" in text


def test_python_launcher():
    assert python_launcher() in {"python", "python3"}
