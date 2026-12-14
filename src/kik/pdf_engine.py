"""PDF من HTML بمتصفح Chromium (Playwright) — العربي RTL بيطلع مظبوط.

ليه متصفح مش WeasyPrint: نفس المحرك اللي بيستخدمه المتصفح، بيفهم العربي
والـRTL والخطوط والجداول من غير مكتبات رندر إضافية. ومفيش أي نت وقت التوليد.
"""
from __future__ import annotations

import html as html_module
import re
from pathlib import Path
from typing import Any

ARABIC_FONT_STACK = (
    "'Segoe UI', 'Noto Naskh Arabic', 'Amiri', 'Traditional Arabic', "
    "'DejaVu Sans', 'Tahoma', sans-serif"
)

BASE_CSS = """
@page {{ size: {page}; margin: {margin}mm; }}
html, body {{ font-family: {fonts}; font-size: {size}pt; line-height: 1.7; }}
body {{ direction: {direction}; text-align: {align}; color: #111; }}
h1 {{ font-size: 1.6em; margin: 0 0 .4em; }}
h2 {{ font-size: 1.3em; margin: 1.1em 0 .4em; }}
h3 {{ font-size: 1.1em; margin: 1em 0 .3em; }}
p, li {{ margin: .35em 0; }}
table {{ border-collapse: collapse; width: 100%; margin: .6em 0; }}
th, td {{ border: 1px solid #bbb; padding: 6px 8px; text-align: inherit; }}
th {{ background: #f2f2f2; }}
code, pre {{ font-family: 'DejaVu Sans Mono', monospace; font-size: .9em;
  background: #f6f6f6; padding: 2px 4px; direction: ltr; text-align: left;
  display: inline-block; }}
pre {{ display: block; padding: 8px; white-space: pre-wrap; }}
blockquote {{ border-{side}: 3px solid #ccc; padding-{side}: 10px; margin: .6em 0; color: #333; }}
.small {{ font-size: .85em; color: #555; }}
{extra}
"""


def playwright_available() -> tuple[bool, str]:
    try:
        import playwright  # noqa: F401
        from playwright.sync_api import sync_playwright  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return False, (
            f"playwright مش متسطب ({type(exc).__name__}). "
            "سطّبه: pip install -r requirements-pdf.txt && playwright install chromium"
        )
    return True, "playwright متسطب"


def wrap_html(
    body: str,
    title: str = "",
    direction: str = "rtl",
    page: str = "A4",
    margin_mm: int = 15,
    font_size: int = 11,
    extra_css: str = "",
) -> str:
    """بيلفّ المحتوى في مستند HTML كامل، جاهز للطباعة."""
    side = "right" if direction == "rtl" else "left"
    css = BASE_CSS.format(
        page=page,
        margin=margin_mm,
        fonts=ARABIC_FONT_STACK,
        size=font_size,
        direction=direction,
        align="right" if direction == "rtl" else "left",
        side=side,
        extra=extra_css,
    )
    safe_title = html_module.escape(title or "مستند")
    return (
        "<!doctype html>\n"
        f'<html lang="{"ar" if direction == "rtl" else "en"}" dir="{direction}">\n'
        "<head><meta charset=\"utf-8\">"
        f"<title>{safe_title}</title><style>{css}</style></head>\n"
        f"<body>{body}</body>\n</html>\n"
    )


_LIST_RE = re.compile(r"^\s*([-*•]|\d+[.)])\s+(.*)$")
_HEAD_RE = re.compile(r"^\s*(#{1,4})\s+(.*)$")


def text_to_html(text: str) -> str:
    """نص عادي أو ماركداون بسيط → HTML (عناوين، نقاط، باراجرافات)."""
    blocks: list[str] = []
    list_items: list[str] = []

    def flush_list() -> None:
        if list_items:
            blocks.append("<ul>" + "".join(f"<li>{item}</li>" for item in list_items) + "</ul>")
            list_items.clear()

    for raw_line in (text or "").splitlines():
        line = raw_line.rstrip()
        if not line.strip():
            flush_list()
            continue
        heading = _HEAD_RE.match(line)
        if heading:
            flush_list()
            level = len(heading.group(1))
            blocks.append(f"<h{level}>{html_module.escape(heading.group(2))}</h{level}>")
            continue
        bullet = _LIST_RE.match(line)
        if bullet:
            list_items.append(html_module.escape(bullet.group(2)))
            continue
        flush_list()
        blocks.append(f"<p>{html_module.escape(line)}</p>")
    flush_list()
    return "\n".join(blocks)


def render_pdf(
    html: str,
    out_path: Path,
    settings: Any = None,
    timeout_ms: int = 30000,
) -> tuple[Path | None, str]:
    """بيطبع HTML لـPDF بمتصفح Chromium. بيرجع (المسار، ملاحظة)."""
    ok, note = playwright_available()
    if not ok:
        return None, note
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        return None, f"playwright مش متاح: {type(exc).__name__}: {exc}"

    document = html if "<html" in (html or "").lower() else wrap_html(html)
    try:
        with sync_playwright() as driver:
            browser = driver.chromium.launch()
            try:
                page = browser.new_page()
                page.set_default_timeout(timeout_ms)
                page.set_content(document, wait_until="load")
                page.emulate_media(media="print")
                page.pdf(path=str(target), print_background=True, prefer_css_page_size=True)
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001
        return None, (
            f"طباعة PDF فشلت: {type(exc).__name__}: {exc}. "
            "لو المتصفح مش متنزّل: playwright install chromium"
        )

    if not target.exists() or target.stat().st_size < 500:
        return None, "الـPDF اتولد فاضي."
    return target, f"PDF جاهز ({target.stat().st_size // 1024} كيلو)"


def text_to_pdf(
    text: str,
    out_path: Path,
    title: str = "",
    settings: Any = None,
    direction: str = "rtl",
) -> tuple[Path | None, str]:
    """نص/ماركداون بسيط → PDF عربي مظبوط، من غير نت."""
    document = wrap_html(text_to_html(text), title=title, direction=direction)
    return render_pdf(document, out_path, settings)


def status() -> dict[str, Any]:
    ok, note = playwright_available()
    return {"available": ok, "note": note}
