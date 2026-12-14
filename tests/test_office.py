"""محرك المستندات: PDF بمتصفح، وWord عربي RTL."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pytest

from kik import docx_engine, pdf_engine


def test_wrap_html_is_rtl_arabic():
    document = pdf_engine.wrap_html("<p>أهلاً</p>", title="عنوان")
    assert 'dir="rtl"' in document and 'lang="ar"' in document
    assert "Segoe UI" in document and "عنوان" in document


def test_wrap_html_ltr():
    document = pdf_engine.wrap_html("<p>hello</p>", direction="ltr")
    assert 'dir="ltr"' in document


def test_text_to_html_markdown():
    html = pdf_engine.text_to_html("# عنوان\n- نقطة أولى\n- نقطة تانية\nسطر عادي")
    assert "<h1>عنوان</h1>" in html
    assert html.count("<li>") == 2
    assert "<p>سطر عادي</p>" in html


def test_text_to_html_escapes_markup():
    html = pdf_engine.text_to_html("<script>alert(1)</script>")
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_playwright_missing_message(monkeypatch):
    monkeypatch.setitem(sys.modules, "playwright", None)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    ok, note = pdf_engine.playwright_available()
    assert ok is False and "requirements-pdf.txt" in note


def test_render_pdf_without_playwright(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "playwright", None)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    path, note = pdf_engine.render_pdf("<p>x</p>", tmp_path / "x.pdf")
    assert path is None and "playwright" in note


def test_render_pdf_real_arabic(tmp_path):
    pytest.importorskip("playwright")
    out = tmp_path / "arabic.pdf"
    path, note = pdf_engine.text_to_pdf(
        "# خطة الشهر\nالمصروفات زادت بسبب الكتب.", out, title="خطة الشهر"
    )
    if path is None:  # المتصفح مش متنزّل على الجهاز ده
        pytest.skip(note)
    assert path.exists() and path.stat().st_size > 1000
    reader = pytest.importorskip("pypdf").PdfReader(str(path))
    assert len(reader.pages) == 1


def test_docx_write_and_read(tmp_path):
    pytest.importorskip("docx")
    out = tmp_path / "plan.docx"
    path, note = docx_engine.write_docx(
        "# خطة الشهر\nالمصروفات زادت.\n- كتب\n- مواصلات", out, title="خطة الشهر"
    )
    assert path is not None and path.exists()
    text = docx_engine.read_docx_text(path)
    assert "المصروفات" in text and "كتب" in text


def test_docx_is_right_to_left(tmp_path):
    pytest.importorskip("docx")
    out = tmp_path / "rtl.docx"
    path, _ = docx_engine.write_docx("كلام عربي", out, title="عنوان")
    with zipfile.ZipFile(path) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    assert "w:bidi" in xml


def test_docx_missing_library(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "docx", None)
    path, note = docx_engine.write_docx("x", tmp_path / "x.docx")
    assert path is None and "requirements-office.txt" in note


def test_office_tools_registered(settings, call_tool):
    answer = call_tool("office_status")
    assert "PDF" in answer and "Word" in answer


def test_make_docx_tool(settings, call_tool):
    pytest.importorskip("docx")
    answer = call_tool("make_docx", text="# عنوان\nكلام", title="تجربة", filename="test-export")
    assert "Word" in answer or "docx" in answer.lower()
