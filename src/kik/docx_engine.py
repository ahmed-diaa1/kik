"""مستندات Word (docx) عربي RTL بـpython-docx.

المهم هنا العربي: الباراجراف بيتظبط على اتجاه من اليمين لليسار (`w:bidi`)
ومحاذاة يمين، عشان الملف يفتح صح في Word على ويندوز مش نص مقلوب.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .pdf_engine import text_to_html  # نفس قواعد الماركداون البسيطة

_HEAD_RE = re.compile(r"^\s*(#{1,4})\s+(.*)$")
_LIST_RE = re.compile(r"^\s*([-*•]|\d+[.)])\s+(.*)$")


def available() -> tuple[bool, str]:
    try:
        import docx  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return False, (
            f"python-docx مش متسطب ({type(exc).__name__}). "
            "سطّبه: pip install -r requirements-office.txt"
        )
    return True, "python-docx متسطب"


def _rtl(paragraph, right_align: bool = True) -> None:
    """اتجاه من اليمين لليسار على مستوى الـXML (اللي Word بيفهمه)."""
    try:
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml.ns import qn

        if right_align:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        properties = paragraph._p.get_or_add_pPr()
        bidi = properties.find(qn("w:bidi"))
        if bidi is None:
            from docx.oxml import OxmlElement

            bidi = OxmlElement("w:bidi")
            properties.append(bidi)
        bidi.set(qn("w:val"), "1")
    except Exception:  # noqa: BLE001 - لو الشكل الداخلي اتغير، منكسرش الملف
        pass


def write_docx(
    text: str,
    out_path: Path,
    title: str = "",
    settings: Any = None,
    rtl: bool = True,
) -> tuple[Path | None, str]:
    """نص/ماركداون بسيط → ملف Word. بيرجع (المسار، ملاحظة)."""
    ok, note = available()
    if not ok:
        return None, note
    from docx import Document
    from docx.shared import Pt

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        document = Document()
        style = document.styles["Normal"]
        style.font.name = "Segoe UI"
        style.font.size = Pt(12)

        if title:
            heading = document.add_heading(title, level=0)
            if rtl:
                _rtl(heading)

        for raw_line in (text or "").splitlines():
            line = raw_line.rstrip()
            if not line.strip():
                continue
            head = _HEAD_RE.match(line)
            if head:
                paragraph = document.add_heading(head.group(2), level=min(len(head.group(1)), 4))
            else:
                bullet = _LIST_RE.match(line)
                if bullet:
                    paragraph = document.add_paragraph(bullet.group(2), style="List Bullet")
                else:
                    paragraph = document.add_paragraph(line)
            if rtl:
                _rtl(paragraph)

        document.save(str(target))
    except Exception as exc:  # noqa: BLE001
        return None, f"كتابة الملف فشلت: {type(exc).__name__}: {exc}"

    if not target.exists() or target.stat().st_size < 500:
        return None, "الملف اتولد فاضي."
    return target, f"مستند Word جاهز ({target.stat().st_size // 1024} كيلو)"


def read_docx_text(path: Path) -> str:
    """نص الملف كله (للتحقق أو للسؤال عليه)."""
    ok, note = available()
    if not ok:
        raise RuntimeError(note)
    from docx import Document

    document = Document(str(path))
    return "\n".join(paragraph.text for paragraph in document.paragraphs if paragraph.text.strip())


def status() -> dict[str, Any]:
    ok, note = available()
    return {"available": ok, "note": note}


__all__ = ["available", "write_docx", "read_docx_text", "status", "text_to_html"]
