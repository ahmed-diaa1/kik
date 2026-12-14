"""أسئلة على الملفات: قراءة PDF/DOCX/نص، تقسيم، فهرسة، ومصادر الإجابة."""
from __future__ import annotations

import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from kik.doc_index import (  # noqa: E402
    Block,
    DocError,
    DocIndex,
    chunk_blocks,
    format_citations,
    normalize_text,
    open_index,
    read_blocks,
)


# ---------------- ملفات تجربة حقيقية ----------------
def make_pdf(path: Path, pages: list[list[str]]) -> Path:
    """PDF صغير مبني بالإيد (نص Helvetica) عشان الاختبار مايحتاجش مكتبة كتابة."""
    objects: list[str] = []
    font_number = 3 + 2 * len(pages)
    kids = " ".join(f"{3 + 2 * index} 0 R" for index in range(len(pages)))
    objects.append("<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>")
    for index, lines in enumerate(pages):
        content_number = 4 + 2 * index
        stream = "BT /F1 12 Tf 72 720 Td 16 TL\n"
        for line in lines:
            stream += f"({escape(line)}) Tj T*\n"
        stream += "ET"
        objects.append(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_number} 0 R >> >> "
            f"/Contents {content_number} 0 R >>"
        )
        objects.append(
            f"<< /Length {len(stream.encode('latin-1'))} >>\nstream\n{stream}\nendstream"
        )
    objects.append(
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    )

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode("latin-1")
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode("latin-1")
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n"
    ).encode("latin-1")
    path.write_bytes(bytes(out))
    return path


def make_docx(path: Path, paragraphs: list[tuple[str, str]]) -> Path:
    """DOCX مبني بالإيد: باراجرافات + ستايل (Heading1 مثلاً)."""
    body = "".join(
        f"<w:p><w:pPr><w:pStyle w:val=\"{style}\"/></w:pPr>"
        f"<w:r><w:t xml:space=\"preserve\">{escape(text)}</w:t></w:r></w:p>"
        for text, style in paragraphs
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-'
        'officedocument.wordprocessingml.document.main+xml"/></Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        'relationships/officeDocument" Target="word/document.xml"/></Relationships>'
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("word/document.xml", document)
    return path


@pytest.fixture
def pdf_file(tmp_path):
    return make_pdf(
        tmp_path / "notes.pdf",
        [
            ["Chapter 1: Budget", "The monthly budget grew by 12 percent in March."],
            ["Chapter 2: Exams", "The final exam is scheduled on the 20th of June."],
        ],
    )


@pytest.fixture
def docx_file(tmp_path):
    return make_docx(
        tmp_path / "plan.docx",
        [
            ("خطة الشهر", "Heading1"),
            ("المصروفات الشهرية زادت الشهر ده بسبب الكتب.", "Normal"),
            ("امتحان الفصل", "Heading1"),
            ("الامتحان يوم 20 يونيو في القاعة 4.", "Normal"),
        ],
    )


@pytest.fixture
def index(tmp_path):
    return DocIndex(tmp_path / "docs.sqlite")


# ---------------- القراءة ----------------
def test_pdf_pages_keep_page_numbers(pdf_file):
    blocks = read_blocks(pdf_file)
    assert [block.page for block in blocks] == [1, 2]
    assert "budget" in blocks[0].text.lower()


def test_docx_sections_from_headings(docx_file):
    blocks = read_blocks(docx_file)
    assert blocks[0].section == "خطة الشهر"
    assert blocks[1].section == "امتحان الفصل"
    assert "20 يونيو" in blocks[1].text


def test_unsupported_type_says_so(tmp_path):
    target = tmp_path / "sheet.xlsx"
    target.write_bytes(b"x")
    with pytest.raises(DocError) as exc:
        read_blocks(target)
    assert "مش مدعوم" in str(exc.value)


def test_empty_text_file_raises(tmp_path):
    target = tmp_path / "empty.txt"
    target.write_text("   \n\n", encoding="utf-8")
    with pytest.raises(DocError):
        read_blocks(target)


def test_text_headings_become_sections(tmp_path):
    target = tmp_path / "notes.md"
    target.write_text("# الفصل الأول\nكلام عن المصروفات.\n\n## الفصل التاني\nكلام عن الامتحان.\n", encoding="utf-8")
    blocks = read_blocks(target)
    assert blocks[0].section == "الفصل الأول"
    assert blocks[1].section == "الفصل التاني"


# ---------------- التقسيم ----------------
def test_short_block_stays_one_chunk():
    chunks = chunk_blocks([Block(text="جملة قصيرة", page=1)])
    assert len(chunks) == 1 and chunks[0].page == 1


def test_long_block_splits_with_overlap():
    text = ". ".join(f"جملة رقم {number} فيها كلام كتير" for number in range(60)) + "."
    chunks = chunk_blocks([Block(text=text, page=3)], size=200, overlap=40)
    assert len(chunks) > 1
    assert all(chunk.page == 3 for chunk in chunks)
    assert all(len(chunk.text) <= 260 for chunk in chunks)


def test_arabic_normalize_strips_definite_article():
    assert normalize_text("الامتحان") == "امتحان"


# ---------------- الفهرس والبحث ----------------
def test_index_adds_and_lists(index, pdf_file):
    doc_id, chunks, message = index.add(pdf_file)
    assert chunks >= 2 and doc_id
    rows = index.docs()
    assert rows and rows[0].name == "notes.pdf" and rows[0].pages == 2
    assert "اتفهرس" in message


def test_reindex_same_content_is_noop(index, pdf_file):
    index.add(pdf_file)
    _, _, message = index.add(pdf_file)
    assert "قبل كده" in message


def test_search_finds_english_with_page(index, pdf_file):
    index.add(pdf_file)
    hits = index.search("final exam date")
    assert hits
    assert hits[0].page in {1, 2}
    assert "20" in hits[0].text or "exam" in hits[0].text.lower()


def test_search_finds_arabic_with_section(index, docx_file):
    index.add(docx_file)
    hits = index.search("امتحان")
    assert hits
    assert hits[0].section
    assert "يونيو" in hits[0].text or "امتحان" in hits[0].text


def test_search_says_nothing_when_absent(index, pdf_file):
    index.add(pdf_file)
    hits = index.search("وصفة الكشري")
    assert hits == []


def test_not_in_file_message(index, pdf_file):
    index.add(pdf_file)
    text = format_citations(index.search("وصفة الكشري"), "وصفة الكشري")
    assert "مش موجودة في الملف" in text or "مفيش حاجة في الملف" in text


def test_citation_render_has_source(index, pdf_file):
    index.add(pdf_file)
    hits = index.search("budget")
    rendered = hits[0].render()
    assert "notes.pdf" in rendered and ("صفحة" in rendered or "قسم" in rendered)


def test_search_scoped_to_one_doc(index, pdf_file, docx_file):
    index.add(pdf_file)
    index.add(docx_file)
    hits = index.search("امتحان", doc="plan.docx")
    assert hits and all(hit.name == "plan.docx" for hit in hits)


def test_search_unknown_doc_returns_nothing(index, pdf_file):
    index.add(pdf_file)
    assert index.search("budget", doc="مش-موجود") == []


def test_remove_drops_document(index, pdf_file):
    doc_id, _, _ = index.add(pdf_file)
    assert index.remove(doc_id) is True
    assert index.docs() == []
    assert index.search("budget") == []
    assert index.remove(doc_id) is False


def test_index_lives_next_to_memory(settings):
    index = open_index(settings)
    assert index.path.parent == settings.memory_dir
    assert index.path.name == "docs.sqlite"


def test_stats_counts(index, pdf_file):
    index.add(pdf_file)
    stats = index.stats()
    assert stats["docs"] == 1 and stats["chunks"] >= 1


# ---------------- الأدوات ----------------
def test_index_document_tool(settings, call_tool, pdf_file, tmp_path):
    target = tmp_path / "notes.pdf"
    pdf_file.rename(target)
    answer = call_tool("index_document", path=str(target))
    assert "اتفهرس" in answer
    listed = call_tool("list_documents")
    assert "notes.pdf" in listed


def test_ask_document_tool_returns_sections(settings, call_tool, pdf_file):
    call_tool("index_document", path=str(pdf_file))
    answer = call_tool("ask_document", question="exam")
    assert "notes.pdf" in answer and ("صفحة" in answer or "قسم" in answer)


def test_ask_document_tool_says_not_in_file(settings, call_tool, pdf_file):
    call_tool("index_document", path=str(pdf_file))
    answer = call_tool("ask_document", question="وصفة الكشري")
    assert "مش موجودة في الملف" in answer


def test_index_document_tool_bad_type(settings, call_tool, tmp_path):
    target = tmp_path / "weird.bin"
    target.write_bytes(b"\x00\x01")
    answer = call_tool("index_document", path=str(target))
    assert "مش هينفع" in answer
