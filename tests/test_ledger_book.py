"""دفتر الشغل العام: حساب المبيعات والمصاريف والمخزون، والقوالب."""
from __future__ import annotations

from datetime import date

import pytest

from kik.ledger_book import Book, format_presets, load_presets, period_bounds


@pytest.fixture
def shelf(tmp_path):
    return Book(tmp_path / "ledger.sqlite", book="main", currency="EGP")


def test_presets_are_generic_and_load(settings):
    presets = load_presets(settings)
    assert {"poultry", "retail", "services", "crops"} <= set(presets)
    poultry = presets["poultry"]
    assert "علف" in poultry["categories"]["expense"]
    assert poultry["stock_items"]


def test_format_presets_lists_titles(settings):
    text = format_presets(settings)
    assert "دواجن" in text and "محل" in text


def test_use_preset_records_choice(shelf, settings):
    ok, message = shelf.use_preset("poultry", settings)
    assert ok and "دواجن" in message
    assert shelf.preset(settings)["name"] == "poultry"


def test_unknown_preset(settings, shelf):
    ok, message = shelf.use_preset("starships", settings)
    assert ok is False and "مفيش قالب" in message


def test_sale_and_expense_totals(shelf):
    shelf.add("sale", "فراخ", qty=10, unit="كيلو", unit_price=70)
    shelf.add("sale", "بيض", amount=200)
    shelf.add("expense", "علف", amount=300)
    totals = shelf.totals()
    assert totals["revenue"] == 900
    assert totals["cost"] == 300
    assert totals["profit"] == 600
    assert totals["margin"] == pytest.approx(66.7, abs=0.1)


def test_missing_amount_rejected(shelf):
    with pytest.raises(ValueError):
        shelf.add("sale", "فراخ")
    with pytest.raises(ValueError):
        shelf.add("expense", "علف")


def test_bad_kind_and_empty_item(shelf):
    with pytest.raises(ValueError):
        shelf.add("gift", "حاجة", amount=10)
    with pytest.raises(ValueError):
        shelf.add("sale", "   ", amount=10)


def test_stock_add_and_sell_reduces(shelf):
    shelf.add("stock", "علف", qty=20, unit="شيكارة")
    shelf.add("sale", "علف", qty=3, unit="شيكارة", amount=150)
    assert shelf.stock()["علف"] == 17


def test_metrics_are_not_money(shelf):
    shelf.add("metric", "نافق", qty=4, unit="عدد")
    assert shelf.totals()["revenue"] == 0
    assert shelf.metrics()[0][0] == "نافق"


def test_by_item_sorted_by_amount(shelf):
    shelf.add("sale", "بيض", amount=100)
    shelf.add("sale", "فراخ", amount=400)
    rows = shelf.by_item(kind="sale")
    assert rows[0][0] == "فراخ"


def test_period_bounds():
    today = date(2026, 12, 12)
    assert period_bounds("اليوم", today) == ("2026-12-12", "2026-12-12")
    assert period_bounds("الشهر", today)[0] == "2026-12-01"
    assert period_bounds("الأسبوع", today)[0] == "2026-12-06"
    assert period_bounds("الكل", today)[0] == ""


def test_report_has_totals_and_stock_warning(shelf, settings):
    shelf.use_preset("poultry", settings)
    shelf.add("sale", "فراخ", amount=1000)
    shelf.add("expense", "علف", amount=400)
    shelf.add("stock", "علف", qty=3, unit="شيكارة")
    text = shelf.report("", "", settings)
    assert "دخل: 1000" in text and "صافي: 600" in text
    assert "اطلب منه" in text


def test_report_without_data(shelf):
    assert "مفيش مبيعات" in shelf.report()


def test_tools_roundtrip(settings, call_tool):
    assert "دواجن" in call_tool("book_presets")
    assert "بقى على قالب" in call_tool("book_use_preset", preset="poultry")
    assert "اتسجل بيع" in call_tool("book_sale", item="فراخ", amount=500)
    assert "اتسجل مصروف" in call_tool("book_expense", item="علف", amount=200)
    assert "اتضاف للمخزون" in call_tool("book_stock", item="علف", qty=10, unit="شيكارة")
    assert "قياس" in call_tool("book_metric", item="نافق", value=2, unit="عدد")
    report = call_tool("book_report", period="الشهر")
    assert "دخل" in report and "صافي" in report


def test_cli_book(settings, capsys):
    from kik.cli import cmd_book

    assert cmd_book(settings, "presets") == 0
    assert "دواجن" in capsys.readouterr().out
    assert cmd_book(settings, "sale", "فراخ", "300") == 0
    assert cmd_book(settings, "report") == 0
    assert "دخل" in capsys.readouterr().out
    assert cmd_book(settings, "sale") == 2
