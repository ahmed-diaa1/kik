"""عروض PowerPoint وجداول Excel بالعربي — محليًا وبـRTL.

نفس مبدأ مستندات Word: العربي لازم يتظبط اتجاهه، وإلا الملف يفتح مقلوب.
- PowerPoint: عرض بعنوان + شرائح من ماركداون بسيط (`#` سلايد جديد، `-` نقاط).
- Excel: جدول من CSV/TSV أو من صفوف، مع اتجاه الورقة RTL وأرقام كأرقام.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

MAX_SLIDES = 40
MAX_ROWS = 5000


def pptx_available() -> tuple[bool, str]:
    try:
        import pptx  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return False, (
            f"python-pptx مش متسطب ({type(exc).__name__}). "
            "سطّبه: pip install -r requirements-office.txt"
        )
    return True, "python-pptx متسطب"


def xlsx_available() -> tuple[bool, str]:
    try:
        import openpyxl  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return False, (
            f"openpyxl مش متسطب ({type(exc).__name__}). "
            "سطّبه: pip install -r requirements-office.txt"
        )
    return True, "openpyxl متسطب"


def _rtl_paragraph(paragraph, size: int | None = None) -> None:
    """اتجاه يمين-يسار على مستوى الـXML، ومحاذاة يمين."""
    try:
        from pptx.enum.text import PP_ALIGN
        from pptx.oxml.ns import qn

        paragraph.alignment = PP_ALIGN.RIGHT
        properties = paragraph._p.get_or_add_pPr()
        properties.set("rtl", "1")
        bidi = properties.find(qn("a:rtl"))
        if bidi is None:
            bidi = properties.makeelement(qn("a:rtl"), {})
            properties.append(bidi)
        if size:
            for run in paragraph.runs:
                run.font.size = size
    except Exception:  # noqa: BLE001
        pass


def parse_slides(text: str, title: str = "") -> list[tuple[str, list[str]]]:
    """ماركداون بسيط → سلايدات: `#` عنوان سلايد، `-` نقطة، سطر عادي = نقطة."""
    slides: list[tuple[str, list[str]]] = []
    current_title = ""
    bullets: list[str] = []

    def flush() -> None:
        nonlocal current_title, bullets
        if current_title or bullets:
            slides.append((current_title, bullets))
        current_title, bullets = "", []

    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            flush()
            current_title = line.lstrip("#").strip()
            continue
        bullets.append(line.lstrip("-*• ").strip())
    flush()
    if not slides:
        slides = [(title or "عرض", ["(مفيش محتوى)"])]
    return slides[:MAX_SLIDES]


def write_pptx(
    text: str,
    out_path: Path,
    title: str = "",
    settings: Any = None,
    rtl: bool = True,
) -> tuple[Path | None, str]:
    """نص/ماركداون → عرض PowerPoint. بيرجع (المسار، ملاحظة)."""
    ok, note = pptx_available()
    if not ok:
        return None, note
    from pptx import Presentation
    from pptx.util import Inches, Pt

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    slides = parse_slides(text, title)
    try:
        deck = Presentation()
        cover = deck.slides.add_slide(deck.slide_layouts[0])
        cover.shapes.title.text = title or (slides[0][0] if slides else "عرض")
        if len(cover.placeholders) > 1:
            cover.placeholders[1].text = ""
        if rtl:
            for shape in cover.shapes:
                if shape.has_text_frame:
                    for paragraph in shape.text_frame.paragraphs:
                        _rtl_paragraph(paragraph)

        for heading, bullets in slides:
            slide = deck.slides.add_slide(deck.slide_layouts[1])
            slide.shapes.title.text = heading or title or "شريحة"
            body = slide.placeholders[1].text_frame
            body.text = bullets[0] if bullets else ""
            for line in bullets[1:]:
                body.add_paragraph().text = line
            if rtl:
                for shape in slide.shapes:
                    if not shape.has_text_frame:
                        continue
                    for paragraph in shape.text_frame.paragraphs:
                        _rtl_paragraph(paragraph, Pt(20) if shape == slide.placeholders[1] else None)
        deck.save(str(target))
    except Exception as exc:  # noqa: BLE001
        return None, f"كتابة العرض فشلت: {type(exc).__name__}: {exc}"

    if not target.exists() or target.stat().st_size < 1000:
        return None, "العرض اتولد فاضي."
    return target, f"عرض PowerPoint جاهز ({len(slides) + 1} شريحة، {target.stat().st_size // 1024} كيلو)"


def parse_table(text: str) -> list[list[str]]:
    """جدول من CSV/TSV أو من سطور مفصولة بفاصلة/تاب."""
    raw = (text or "").strip()
    if not raw:
        return []
    sample = raw.splitlines()[0]
    delimiter = "\t" if "\t" in sample else ("," if "," in sample else None)
    rows: list[list[str]] = []
    if delimiter:
        reader = csv.reader(io.StringIO(raw), delimiter=delimiter)
        rows = [[cell.strip() for cell in row] for row in reader if any(cell.strip() for cell in row)]
    else:
        rows = [[part.strip() for part in line.split("|")] for line in raw.splitlines() if line.strip()]
    return rows[:MAX_ROWS]


def _cell_value(raw: str):
    text = (raw or "").strip()
    if not text:
        return ""
    try:
        if text.replace(".", "", 1).lstrip("-").isdigit():
            return float(text) if "." in text else int(text)
    except ValueError:
        pass
    return text


def write_xlsx(
    text: str,
    out_path: Path,
    sheet_title: str = "Sheet1",
    settings: Any = None,
    rtl: bool = True,
) -> tuple[Path | None, str]:
    """جدول → ملف Excel، والأرقام تفضل أرقام. بيرجع (المسار، ملاحظة)."""
    ok, note = xlsx_available()
    if not ok:
        return None, note
    from openpyxl import Workbook
    from openpyxl.styles import Font

    rows = parse_table(text)
    if not rows:
        return None, "مفيش صفوف واضحة. ابعت جدول CSV (فاصلة) أو TSV (تاب) أو سطور بـ|."
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        book = Workbook()
        sheet = book.active
        sheet.title = (sheet_title or "Sheet1")[:31]
        if rtl:
            sheet.sheet_view.rightToLeft = True
        for row_index, row in enumerate(rows, start=1):
            for column_index, cell in enumerate(row, start=1):
                target_cell = sheet.cell(row=row_index, column=column_index, value=_cell_value(cell))
                if row_index == 1:
                    target_cell.font = Font(bold=True)
        for column_index, _ in enumerate(rows[0], start=1):
            letter = sheet.cell(row=1, column=column_index).column_letter
            width = max(len(str(row[column_index - 1])) for row in rows if len(row) >= column_index)
            sheet.column_dimensions[letter].width = min(40, max(10, width + 4))
        sheet.freeze_panes = "A2"
        book.save(str(target))
    except Exception as exc:  # noqa: BLE001
        return None, f"كتابة الجدول فشلت: {type(exc).__name__}: {exc}"

    if not target.exists() or target.stat().st_size < 1000:
        return None, "الملف اتولد فاضي."
    return target, f"ملف Excel جاهز ({len(rows)} صف، {target.stat().st_size // 1024} كيلو)"


def status() -> dict[str, Any]:
    pptx_ok, pptx_note = pptx_available()
    xlsx_ok, xlsx_note = xlsx_available()
    return {
        "pptx": pptx_ok,
        "pptx_note": pptx_note,
        "xlsx": xlsx_ok,
        "xlsx_note": xlsx_note,
    }
