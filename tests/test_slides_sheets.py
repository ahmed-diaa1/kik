"""عروض PowerPoint وجداول Excel بالعربي."""
from __future__ import annotations

import sys
import zipfile

import pytest

from kik import slides_sheets


def test_parse_slides_from_markdown():
    slides = slides_sheets.parse_slides("# مقدمة\n- نقطة\n# تفاصيل\nسطر عادي")
    assert slides[0] == ("مقدمة", ["نقطة"])
    assert slides[1][0] == "تفاصيل" and "سطر عادي" in slides[1][1]


def test_parse_slides_empty_gives_placeholder():
    assert slides_sheets.parse_slides("")[0][1] == ["(مفيش محتوى)"]


def test_parse_table_csv():
    rows = slides_sheets.parse_table("المادة,الدرجة\nشبكات,90\nرياضة,80")
    assert rows[0] == ["المادة", "الدرجة"] and rows[1] == ["شبكات", "90"]


def test_parse_table_pipes():
    rows = slides_sheets.parse_table("الاسم | العدد\nدجاج | 40")
    assert rows[0] == ["الاسم", "العدد"]


def test_parse_table_tabs():
    rows = slides_sheets.parse_table("a\tb\n1\t2")
    assert rows[0] == ["a", "b"]


def test_numbers_stay_numbers():
    assert slides_sheets._cell_value("42") == 42
    assert slides_sheets._cell_value("3.5") == 3.5
    assert slides_sheets._cell_value("شبكات") == "شبكات"
    assert slides_sheets._cell_value("") == ""


def test_write_pptx(tmp_path):
    pytest.importorskip("pptx")
    out = tmp_path / "deck.pptx"
    path, note = slides_sheets.write_pptx(
        "# المقدمة\n- تعريف الشبكة\n# الخلاصة\n- الشبكة بتوصل الأجهزة",
        out,
        title="شبكات",
    )
    assert path is not None and path.exists()
    assert "PowerPoint" in note
    with zipfile.ZipFile(path) as archive:
        slides = [name for name in archive.namelist() if name.startswith("ppt/slides/slide")]
    assert len(slides) >= 2


def test_write_pptx_rtl_flag(tmp_path):
    pytest.importorskip("pptx")
    out = tmp_path / "rtl.pptx"
    path, _ = slides_sheets.write_pptx("# عنوان\n- نقطة", out, title="عرض")
    with zipfile.ZipFile(path) as archive:
        xml = archive.read("ppt/slides/slide2.xml").decode("utf-8")
    assert "rtl" in xml


def test_write_xlsx_roundtrip(tmp_path):
    pytest.importorskip("openpyxl")
    from openpyxl import load_workbook

    out = tmp_path / "table.xlsx"
    path, note = slides_sheets.write_xlsx("المادة,الدرجة\nشبكات,90\nرياضة,80", out, sheet_title="الدرجات")
    assert path is not None and "Excel" in note
    book = load_workbook(str(path))
    sheet = book.active
    assert sheet.title == "الدرجات"
    assert sheet["A2"].value == "شبكات" and sheet["B2"].value == 90
    assert sheet.sheet_view.rightToLeft is True


def test_write_xlsx_empty_table(tmp_path):
    path, note = slides_sheets.write_xlsx("", tmp_path / "x.xlsx")
    assert path is None and "صفوف" in note


def test_pptx_missing_library(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "pptx", None)
    path, note = slides_sheets.write_pptx("x", tmp_path / "x.pptx")
    assert path is None and "requirements-office.txt" in note


def test_xlsx_missing_library(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "openpyxl", None)
    path, note = slides_sheets.write_xlsx("a,b", tmp_path / "x.xlsx")
    assert path is None and "requirements-office.txt" in note


def test_tools_make_pptx_and_xlsx(settings, call_tool):
    pytest.importorskip("pptx")
    pytest.importorskip("openpyxl")
    deck = call_tool("make_pptx", text="# عنوان\n- نقطة", title="تجربة", filename="deck-test")
    sheet = call_tool("make_xlsx", table="a,b\n1,2", filename="sheet-test")
    assert "PowerPoint" in deck
    assert "Excel" in sheet
    status = call_tool("office_status")
    assert "PowerPoint" in status and "Excel" in status
