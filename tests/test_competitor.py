"""مراقبة المنافسين: خط أساس، تغيير حقيقي، ومن غير نت."""
from __future__ import annotations

import pytest

from kik import competitor


@pytest.fixture
def watch(settings):
    ok, _ = competitor.add(settings, "https://example.com/prices", name="منافس أ")
    assert ok
    return settings


def pages(**mapping):
    def fetch(url):
        return mapping.get(url, "")

    return fetch


def test_add_and_list(settings):
    ok, message = competitor.add(settings, "https://example.com/a", name="أ")
    assert ok and "بقيت بتراقب" in message
    assert "أ" in competitor.format_watches(settings)


def test_add_rejects_bad_url(settings):
    ok, message = competitor.add(settings, "example.com")
    assert ok is False and "http" in message


def test_add_rejects_duplicate(settings):
    competitor.add(settings, "https://example.com/a")
    ok, message = competitor.add(settings, "https://example.com/a")
    assert ok is False and "بالفعل" in message


def test_remove(settings):
    competitor.add(settings, "https://example.com/a", name="أ")
    ok, _ = competitor.remove(settings, "أ")
    assert ok and competitor.load(settings) == []


def test_remove_unknown(settings):
    ok, message = competitor.remove(settings, "مش موجود")
    assert ok is False and "مفيش" in message


def test_first_check_is_baseline_not_change(watch):
    report, changes = competitor.check_all(
        watch, fetch=pages(**{"https://example.com/prices": "سعر 100"}), online=True
    )
    assert changes == []
    assert "خط أساس" in report


def test_second_check_detects_change(watch):
    competitor.check_all(
        watch, fetch=pages(**{"https://example.com/prices": "سعر 100\nعرض 1"}), online=True
    )
    report, changes = competitor.check_all(
        watch,
        fetch=pages(**{"https://example.com/prices": "سعر 120\nعرض 1\nعرض 2"}),
        online=True,
    )
    assert changes and "منافس أ" in changes[0]
    assert "سعر 120" in changes[0] or "عرض 2" in changes[0]


def test_same_content_no_change(watch):
    text = "سعر 100"
    competitor.check_all(watch, fetch=pages(**{"https://example.com/prices": text}), online=True)
    _, changes = competitor.check_all(
        watch, fetch=pages(**{"https://example.com/prices": "سعر   100"}), online=True
    )
    assert changes == []  # مسافات زيادة مش تغيير


def test_empty_page_is_not_a_change(watch):
    competitor.check_all(watch, fetch=pages(**{"https://example.com/prices": "سعر 100"}), online=True)
    report, changes = competitor.check_all(
        watch, fetch=pages(**{"https://example.com/prices": ""}), online=True
    )
    assert changes == [] and "فاضية" in report


def test_fetch_error_reported(watch):
    def boom(url):
        raise RuntimeError("الشبكة وقعت")

    report, changes = competitor.check_all(watch, fetch=boom, online=True)
    assert changes == [] and "فشل" in report


def test_offline_defers(watch):
    report, changes = competitor.check_all(watch, fetch=pages(), online=False)
    assert changes == [] and "الطابور" in report
    from kik.offline import OfflineQueue, queue_path

    assert OfflineQueue(queue_path(watch)).count() == 1


def test_diff_summary_marks_added_and_removed():
    summary = competitor.diff_summary("سطر قديم\nسطر ثابت", "سطر ثابت\nسطر جديد")
    assert "جديد" in summary and "اتشال" in summary


def test_tools(settings, call_tool):
    assert "بقيت بتراقب" in call_tool("watch_competitor", url="https://example.com/x", title="ب")
    assert "ب" in call_tool("list_competitors")
    assert "اتشالت" in call_tool("unwatch_competitor", name_or_url="ب")


def test_cli(settings, capsys):
    from kik.cli import cmd_competitor

    assert cmd_competitor(settings, "add", "https://example.com/z", "ج") == 0
    assert "بقيت بتراقب" in capsys.readouterr().out
    assert cmd_competitor(settings, "list") == 0
    assert "ج" in capsys.readouterr().out
    assert cmd_competitor(settings, "add") == 2
