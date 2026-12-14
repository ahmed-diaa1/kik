"""سقف الصرف اليومي: رقم صلب، سجل، ورفض واضح."""
from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from kik.spend import SpendLedger, ledger


@pytest.fixture
def book(tmp_path):
    return SpendLedger(tmp_path / "spend.sqlite", limit=500, currency="EGP")


def test_no_limit_means_no_spending(tmp_path):
    empty = SpendLedger(tmp_path / "s.sqlite", limit=0)
    ok, message = empty.check(10)
    assert ok is False and "سقف" in message


def test_within_limit_allowed(book):
    ok, message = book.check(200, purpose="كتاب")
    assert ok is True and "مسموح" in message and "300" in message


def test_over_limit_refused(book):
    ok, message = book.check(600)
    assert ok is False and "مرفوض" in message


def test_recording_reduces_remaining(book):
    book.spend(300, "كتب")
    assert book.spent_today() == 300
    assert book.remaining() == 200
    ok, message = book.check(250)
    assert ok is False and "200" in message


def test_refused_spend_is_recorded_for_transparency(book):
    book.spend(900, "لابتوب")
    rows = book.history()
    assert rows and rows[0].approved is False


def test_other_currency_refused(book):
    ok, message = book.check(100, currency="USD")
    assert ok is False and "USD" in message


def test_zero_and_negative_refused(book):
    assert book.check(0)[0] is False
    assert book.check(-5)[0] is False


def test_non_number_refused(book):
    assert book.check("كتير")[0] is False


def test_undo_last_removes_entry(book):
    book.spend(100, "تجربة")
    ok, message = book.undo_last()
    assert ok is True and "اتشال" in message
    assert book.spent_today() == 0


def test_undo_without_entries(tmp_path):
    empty = SpendLedger(tmp_path / "s.sqlite", limit=100)
    assert empty.undo_last()[0] is False


def test_report_shape(book):
    book.spend(50, "مواصلات")
    text = book.report()
    assert "سقف النهارده 500" in text and "مواصلات" in text


def test_limit_from_settings(settings):
    active = replace(settings, daily_spend_limit=250)
    book = ledger(active)
    assert book.limit == 250


def test_tools(settings, call_tool):
    from dataclasses import replace as dc_replace

    active = dc_replace(settings, daily_spend_limit=100)
    assert "سقف" in call_tool("spend_status", overrides={"daily_spend_limit": 100})
    answer = call_tool("spend_check", overrides={"daily_spend_limit": 100}, amount=150)
    assert "مرفوض" in answer
    recorded = call_tool("spend_record", overrides={"daily_spend_limit": 100}, amount=40, purpose="كتب")
    assert "مسموح" in recorded or "40" in recorded


def test_cli_set_and_report(settings, capsys, tmp_path, monkeypatch):
    from kik.cli import cmd_spend

    # مخزن الإعدادات مؤقت: الاختبار مش بيكتب في .env بتاع المشروع
    active = replace(settings, repo_root=tmp_path)
    assert cmd_spend(active, "set", "300") == 0
    out = capsys.readouterr().out
    assert "300" in out
    assert "DAILY_SPEND_LIMIT=300" in (tmp_path / ".env").read_text(encoding="utf-8")
    assert cmd_spend(active, "report") == 0


def test_cli_set_rejects_garbage(settings, tmp_path):
    from kik.cli import cmd_spend

    active = replace(settings, repo_root=tmp_path)
    assert cmd_spend(active, "set", "كتير") == 2
