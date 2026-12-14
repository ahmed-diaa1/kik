"""أسئلة على ملفاتك، محليًا وبالكامل: PDF و DOCX و نص.

الفكرة:
1. بنقرا الملف لبلوكات، وكل بلوك معاه رقم الصفحة (لو PDF) أو اسم القسم
   (لو DOCX/نص فيه عناوين).
2. بنقسّمه أجزاء صغيرة (chunks) بتداخل بسيط عشان الإجابة ماتتقطّعش.
3. بنفهرسه في SQLite جنب ملف الذاكرة: `data/memory/docs.sqlite` —
   بحث بالكلمات (FTS5 مطبّع للعربي) + بحث بالمعنى (نفس موديل الـembeddings).
4. السؤال بيرجع مقاطع مع مصدرها: الصفحة أو القسم. ولو مفيش حاجة عدّت بوابة
   الثقة، بنقول "مش في الملف" بدل ما نملأ الفراغ.

كل حاجة على الجهاز، ومن غير نت (الموديل المحلي أو حتى بدون موديل: المقاطع
نفسها بتترجع).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable
from xml.etree import ElementTree

from .embeddings import MARGIN, RRF_K, Embedder, normalize_text

SUPPORTED = {".pdf", ".docx", ".txt", ".md", ".markdown", ".text"}
# قواعد "فيه دليل فعلاً": لازم المقطع يشترك في كلمة مع السؤال، أو درجته عالية
# وباينة عن الباقي. من غير القاعدة دي، الموديل الصغير بيرجّع "أقرب" مقطع
# لأي سؤال حتى لو الملف مالوش علاقة بيه.
MIN_OVERLAP = 0.30
HIGH_SCORE = 0.86
HIGH_MARGIN = 0.05
# طبقة تانية: "أقرب حاجة، بس مش متأكد" — بتفيد لما السؤال بلغة والملف بلغة
# تانية، وبنقول للموديل صريح إنها مش مؤكدة.
LOOSE_SCORE = 0.75
LOOSE_MARGIN = 0.02
# كلمات وظيفية مش بتحسب في التداخل (عشان "في/من/على" ماتخليش أي مقطع "مدعوم").
STOPWORDS = {
    "في", "من", "علي", "عن", "الي", "ان", "انه", "ايه", "هو", "هي", "مع",
    "عشان", "ليه", "ازاي", "كام", "مش", "لا", "ما", "و", "او", "ثم", "قد",
    "كل", "بعد", "قبل", "يا", "the", "a", "an", "of", "to", "in", "on",
    "is", "are", "was", "were", "do", "does", "how", "what", "when", "where",
    "who", "why", "and", "or", "for", "it", "this", "that", "with", "i",
}
CHUNK_CHARS = 700
CHUNK_OVERLAP = 120
MAX_CHUNKS = 4000
SCHEMA_VERSION = 1

_SENTENCE_SPLIT = re.compile(r"(?<=[\.\!\?؟۔])\s+|\n+")
_HEADING_LINE = re.compile(r"^\s{0,3}#{1,6}\s+(.+)$")


class DocError(RuntimeError):
    """مشكلة في الملف نفسه (نوع مش مدعوم، أو مفيش نص)."""


@dataclass
class Block:
    text: str
    page: int | None = None
    section: str = ""


@dataclass
class Citation:
    doc_id: str
    name: str
    page: int | None
    section: str
    text: str
    score: float
    source: str  # fts | vector | fts+vector
    confident: bool = True

    @property
    def where(self) -> str:
        bits = [self.name]
        if self.page:
            bits.append(f"صفحة {self.page}")
        if self.section:
            bits.append(f"قسم: {self.section}")
        return " · ".join(bits)

    def render(self) -> str:
        body = " ".join(self.text.split())
        mark = "" if self.confident else " (مش متأكد)"
        return f"[{self.where}{mark}]\n{body}"


# ---------------- القراءة ----------------
def _read_pdf(path: Path) -> list[Block]:
    try:
        from pypdf import PdfReader
    except Exception as exc:  # noqa: BLE001
        raise DocError(
            f"قراءة PDF محتاجة pypdf: pip install -r requirements-docs.txt ({type(exc).__name__})"
        ) from exc
    try:
        reader = PdfReader(str(path))
    except Exception as exc:  # noqa: BLE001
        raise DocError(f"الملف مش PDF سليم: {type(exc).__name__}") from exc

    blocks: list[Block] = []
    for number, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:  # noqa: BLE001 - صفحة تالفة ماتوقفش الملف كله
            text = ""
        text = text.strip()
        if text:
            blocks.append(Block(text=text, page=number))
    if not blocks:
        raise DocError(
            "الـPDF مفيهوش نص قابل للقراءة (غالبًا صور ممسوحة). "
            "الـOCR مش موجود في النسخة دي، فمش هخمّن."
        )
    return blocks


def _docx_paragraphs(path: Path) -> list[tuple[str, str]]:
    """(النص، الستايل) لكل باراجراف — من غير python-docx."""
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(path) as archive:
            xml = archive.read("word/document.xml")
    except (KeyError, zipfile.BadZipFile) as exc:
        raise DocError(f"الملف مش DOCX سليم: {type(exc).__name__}") from exc

    root = ElementTree.fromstring(xml)
    out: list[tuple[str, str]] = []
    for paragraph in root.iter(f"{ns}p"):
        style = ""
        style_node = paragraph.find(f"{ns}pPr/{ns}pStyle")
        if style_node is not None:
            style = style_node.get(f"{ns}val", "") or ""
        pieces = [node.text or "" for node in paragraph.iter(f"{ns}t")]
        text = "".join(pieces).strip()
        if text:
            out.append((text, style))
    return out


def _read_docx(path: Path) -> list[Block]:
    paragraphs = _docx_paragraphs(path)
    if not paragraphs:
        raise DocError("الـDOCX مفيهوش نص.")
    blocks: list[Block] = []
    section = ""
    for text, style in paragraphs:
        lowered = style.lower()
        if lowered.startswith("heading") or lowered.startswith("title") or "عنوان" in lowered:
            section = text
            continue
        blocks.append(Block(text=text, page=None, section=section))
    return blocks


def _read_text(path: Path) -> list[Block]:
    try:
        raw = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raw = path.read_text(encoding="utf-8", errors="replace")
    blocks: list[Block] = []
    section = ""
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            blocks.append(Block(text="\n".join(buffer).strip(), page=None, section=section))
            buffer.clear()

    for line in raw.splitlines():
        heading = _HEADING_LINE.match(line)
        if heading:
            flush()
            section = heading.group(1).strip()
            continue
        if not line.strip():
            flush()
            continue
        buffer.append(line)
    flush()
    if not blocks:
        raise DocError("الملف فاضي.")
    return blocks


READERS = {
    ".pdf": _read_pdf,
    ".docx": _read_docx,
    ".txt": _read_text,
    ".md": _read_text,
    ".markdown": _read_text,
    ".text": _read_text,
}


def read_blocks(path: Path) -> list[Block]:
    suffix = path.suffix.lower()
    reader = READERS.get(suffix)
    if reader is None:
        raise DocError(
            f"النوع {suffix or '(مفيش امتداد)'} مش مدعوم. المدعوم: "
            + "، ".join(sorted(SUPPORTED))
        )
    if not path.exists():
        raise DocError(f"الملف مش موجود: {path}")
    return reader(path)


# ---------------- التقسيم ----------------
def content_tokens(text: str) -> set[str]:
    """كلمات ذات معنى: مطبّعة، من غير كلمات وظيفية، ومن غير اللي طوله 1."""
    return {
        token
        for token in normalize_text(text).split()
        if token and token not in STOPWORDS and len(token) > 1
    }


def overlap_ratio(query_tokens: set[str], text: str) -> float:
    if not query_tokens:
        return 0.0
    shared = query_tokens & content_tokens(text)
    return len(shared) / len(query_tokens)


def chunk_blocks(
    blocks: Iterable[Block],
    size: int = CHUNK_CHARS,
    overlap: int = CHUNK_OVERLAP,
) -> list[Block]:
    """بيقسم البلوكات لأجزاء متقاربة الحجم، مع تداخل بسيط."""
    chunks: list[Block] = []
    for block in blocks:
        text = " ".join(block.text.split())
        if not text:
            continue
        if len(text) <= size:
            chunks.append(Block(text=text, page=block.page, section=block.section))
            continue

        sentences = [piece for piece in _SENTENCE_SPLIT.split(text) if piece]
        current = ""
        for sentence in sentences:
            if not current:
                current = sentence
                continue
            if len(current) + len(sentence) + 1 <= size:
                current = f"{current} {sentence}"
                continue
            chunks.append(Block(text=current, page=block.page, section=block.section))
            tail = current[-overlap:] if overlap else ""
            current = f"{tail} {sentence}".strip() if tail else sentence
            if len(current) > size:  # جملة واحدة أطول من الحد
                chunks.append(Block(text=current[:size], page=block.page, section=block.section))
                current = current[size - overlap :] if overlap else ""
        if current.strip():
            chunks.append(Block(text=current.strip(), page=block.page, section=block.section))
    return chunks


# ---------------- الفهرس ----------------
@dataclass
class DocRow:
    id: str
    name: str
    path: str
    kind: str
    pages: int
    chunks: int
    added: str


class DocIndex:
    """فهرس ملفات محلي في `data/memory/docs.sqlite`."""

    def __init__(self, path: Path, embedder: Embedder | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.embedder = embedder or Embedder()
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS docs("
                " id TEXT PRIMARY KEY, name TEXT, path TEXT, kind TEXT,"
                " pages INTEGER, chunks INTEGER, added TEXT, hash TEXT)"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS chunks("
                " id TEXT PRIMARY KEY, doc_id TEXT, ord INTEGER, page INTEGER,"
                " section TEXT, text TEXT)"
            )
            conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5("
                " id UNINDEXED, norm, tokenize='unicode61')"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS chunk_vectors("
                " id TEXT PRIMARY KEY, dim INTEGER, vector BLOB, model TEXT)"
            )
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.commit()

    # ---------- كتابة ----------
    def add(self, path: Path, name: str = "") -> tuple[str, int, str]:
        """بيفهرس ملف. بيرجع (doc_id، عدد الأجزاء، رسالة)."""
        path = Path(path)
        blocks = read_blocks(path)
        chunks = chunk_blocks(blocks)
        if not chunks:
            raise DocError("مفيش نص يتفهرس في الملف ده.")

        doc_id = hashlib.sha1(str(path.resolve()).encode("utf-8")).hexdigest()[:12]
        digest = hashlib.sha1("".join(chunk.text for chunk in chunks).encode("utf-8")).hexdigest()
        pages = len({block.page for block in blocks if block.page})
        display = name or path.name

        with self._connect() as conn:
            old = conn.execute("SELECT hash FROM docs WHERE id = ?", (doc_id,)).fetchone()
            if old is not None and old["hash"] == digest:
                return doc_id, int(
                    conn.execute(
                        "SELECT count(*) FROM chunks WHERE doc_id = ?", (doc_id,)
                    ).fetchone()[0]
                ), "الملف ده متفهرس قبل كده ومحتواه ماتغيرش."

            self._forget_rows(conn, doc_id)
            conn.execute(
                "INSERT OR REPLACE INTO docs(id, name, path, kind, pages, chunks, added, hash)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (
                    doc_id,
                    display,
                    str(path.resolve()),
                    path.suffix.lower(),
                    pages,
                    len(chunks),
                    _now(),
                    digest,
                ),
            )
            for order, chunk in enumerate(chunks):
                chunk_id = f"{doc_id}:{order:05d}"
                conn.execute(
                    "INSERT INTO chunks(id, doc_id, ord, page, section, text) VALUES(?,?,?,?,?,?)",
                    (chunk_id, doc_id, order, chunk.page, chunk.section, chunk.text),
                )
                conn.execute(
                    "INSERT INTO chunks_fts(id, norm) VALUES(?,?)",
                    (chunk_id, normalize_text(chunk.text)),
                )
            conn.commit()

        embed = getattr(self.embedder, "embed_passages", self.embedder.embed)
        vectors = embed([chunk.text for chunk in chunks])
        if vectors:
            with self._connect() as conn:
                for order, vector in enumerate(vectors):
                    conn.execute(
                        "INSERT OR REPLACE INTO chunk_vectors(id, dim, vector, model)"
                        " VALUES(?,?,?,?)",
                        (
                            f"{doc_id}:{order:05d}",
                            len(vector),
                            json.dumps(vector, separators=(",", ":")).encode("utf-8"),
                            self.embedder.model_name,
                        ),
                    )
                conn.commit()

        page_text = f" من {pages} صفحة" if pages else ""
        return doc_id, len(chunks), f"اتفهرس: {len(chunks)} جزء{page_text}."

    def _forget_rows(self, conn: sqlite3.Connection, doc_id: str) -> None:
        ids = [
            row["id"]
            for row in conn.execute("SELECT id FROM chunks WHERE doc_id = ?", (doc_id,)).fetchall()
        ]
        for chunk_id in ids:
            conn.execute("DELETE FROM chunks_fts WHERE id = ?", (chunk_id,))
            conn.execute("DELETE FROM chunk_vectors WHERE id = ?", (chunk_id,))
        conn.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
        conn.execute("DELETE FROM docs WHERE id = ?", (doc_id,))

    def remove(self, doc_id: str) -> bool:
        with self._connect() as conn:
            exists = conn.execute("SELECT 1 FROM docs WHERE id = ?", (doc_id,)).fetchone()
            if exists is None:
                return False
            self._forget_rows(conn, doc_id)
            conn.commit()
            return True

    # ---------- قراءة ----------
    def docs(self) -> list[DocRow]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM docs ORDER BY added DESC").fetchall()
        return [
            DocRow(
                id=row["id"],
                name=row["name"],
                path=row["path"],
                kind=row["kind"],
                pages=int(row["pages"] or 0),
                chunks=int(row["chunks"] or 0),
                added=str(row["added"] or ""),
            )
            for row in rows
        ]

    def resolve(self, name: str) -> DocRow | None:
        """يلاقي ملف بالاسم أو بجزء من الاسم أو بالـ id."""
        wanted = (name or "").strip().lower()
        if not wanted:
            return None
        rows = self.docs()
        for row in rows:
            if row.id == wanted:
                return row
        for row in rows:
            if row.name.lower() == wanted:
                return row
        for row in rows:
            if wanted in row.name.lower():
                return row
        return None

    # ---------- بحث ----------
    def _match(self, query: str) -> str:
        tokens = [token for token in normalize_text(query).split() if token]
        return " OR ".join(f'"{token}"*' for token in tokens[:12])

    def _lexical(self, query: str, doc_id: str | None, limit: int) -> list[tuple[str, float]]:
        match = self._match(query)
        if not match:
            return []
        sql = (
            "SELECT f.id AS id, bm25(chunks_fts) AS rank FROM chunks_fts f"
            " JOIN chunks c ON c.id = f.id WHERE chunks_fts MATCH ?"
        )
        params: list[Any] = [match]
        if doc_id:
            sql += " AND c.doc_id = ?"
            params.append(doc_id)
        sql += " ORDER BY rank LIMIT ?"
        params.append(limit)
        try:
            with self._connect() as conn:
                rows = conn.execute(sql, params).fetchall()
        except sqlite3.Error:
            return []
        return [(row["id"], 1.0 / (1 + abs(row["rank"] or 0))) for row in rows]

    def _semantic(self, query: str, doc_id: str | None, limit: int) -> list[tuple[str, float]]:
        get_vector = getattr(self.embedder, "embed_query", None)
        target = get_vector(query) if get_vector else (self.embedder.embed([query]) or [None])[0]
        if not target:
            return []
        sql = "SELECT v.id AS id, v.vector AS vector FROM chunk_vectors v"
        params: list[Any] = []
        if doc_id:
            sql += " JOIN chunks c ON c.id = v.id WHERE c.doc_id = ?"
            params.append(doc_id)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        scored: list[tuple[str, float]] = []
        for row in rows:
            try:
                stored = json.loads(row["vector"])
            except (json.JSONDecodeError, TypeError):
                continue
            if len(stored) != len(target):
                continue
            dot = sum(a * b for a, b in zip(stored, target))
            norm = math.sqrt(sum(a * a for a in stored)) * math.sqrt(sum(b * b for b in target))
            if norm == 0:
                continue
            scored.append((row["id"], dot / norm))
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:limit]

    def _gate(self, hits: list[tuple[str, float]]) -> list[tuple[str, float]]:
        if not hits:
            return []
        floor = getattr(self.embedder, "floor", lambda: 0.45)()
        best = hits[0][1]
        mean = sum(score for _, score in hits) / len(hits)
        if best < floor:
            return []
        if len(hits) > 1 and (best - mean) < MARGIN:
            return []
        window = getattr(self.embedder, "window", lambda: 0.25)()
        cutoff = max(floor, best - window)
        return [hit for hit in hits if hit[1] >= cutoff]

    def search(self, query: str, doc: str = "", limit: int = 5) -> list[Citation]:
        """بيرجع مقاطع مع مصدرها، أو [] لو مفيش دليل كفاية."""
        if not (query or "").strip():
            return []
        doc_id = None
        if (doc or "").strip():
            row = self.resolve(doc)
            if row is None:
                return []
            doc_id = row.id

        lexical = self._lexical(query, doc_id, limit * 4)
        semantic_all = self._semantic(query, doc_id, limit * 4)
        semantic = self._gate(semantic_all)
        margin = 0.0
        if semantic_all:
            best = semantic_all[0][1]
            mean = sum(score for _, score in semantic_all) / len(semantic_all)
            margin = best - mean
        semantic_scores = dict(semantic)

        lexical_ids = {chunk_id for chunk_id, _ in lexical}
        scores: dict[str, float] = {}
        sources: dict[str, str] = {}
        for rank, (chunk_id, _) in enumerate(lexical, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1 / (RRF_K + rank)
            sources[chunk_id] = "fts"
        for rank, (chunk_id, _) in enumerate(semantic, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1 / (RRF_K + rank)
            sources[chunk_id] = "fts+vector" if chunk_id in lexical_ids else "vector"

        if not scores:
            return self._loose(semantic_all, margin, limit)

        query_tokens = content_tokens(query)
        ranked = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
        citations: list[Citation] = []
        with self._connect() as conn:
            for chunk_id, score in ranked:
                row = conn.execute(
                    "SELECT c.text, c.page, c.section, d.name FROM chunks c"
                    " JOIN docs d ON d.id = c.doc_id WHERE c.id = ?",
                    (chunk_id,),
                ).fetchone()
                if row is None:
                    continue
                text = str(row["text"])
                supported = chunk_id in lexical_ids
                if not supported:
                    vector_score = semantic_scores.get(chunk_id, 0.0)
                    supported = (
                        overlap_ratio(query_tokens, text) >= MIN_OVERLAP
                        or (vector_score >= HIGH_SCORE and margin >= HIGH_MARGIN)
                    )
                if not supported:
                    continue
                citations.append(
                    Citation(
                        doc_id=chunk_id.split(":")[0],
                        name=str(row["name"]),
                        page=int(row["page"]) if row["page"] else None,
                        section=str(row["section"] or ""),
                        text=text,
                        score=score,
                        source=sources.get(chunk_id, "fts"),
                    )
                )
                if len(citations) >= limit:
                    break

        if citations:
            return citations
        return self._loose(semantic_all, margin, limit)

    def _loose(
        self,
        semantic_all: list[tuple[str, float]],
        margin: float,
        limit: int,
    ) -> list[Citation]:
        """أقرب مقاطع بالمعنى، بس معلّمة "مش متأكد" — مش إجابة مؤكدة."""
        if not semantic_all:
            return []
        best = semantic_all[0][1]
        if best < LOOSE_SCORE or margin < LOOSE_MARGIN:
            return []
        citations: list[Citation] = []
        with self._connect() as conn:
            for chunk_id, score in semantic_all[: max(1, min(limit, 3))]:
                row = conn.execute(
                    "SELECT c.text, c.page, c.section, d.name FROM chunks c"
                    " JOIN docs d ON d.id = c.doc_id WHERE c.id = ?",
                    (chunk_id,),
                ).fetchone()
                if row is None:
                    continue
                citations.append(
                    Citation(
                        doc_id=chunk_id.split(":")[0],
                        name=str(row["name"]),
                        page=int(row["page"]) if row["page"] else None,
                        section=str(row["section"] or ""),
                        text=str(row["text"]),
                        score=score,
                        source="vector",
                        confident=False,
                    )
                )
        return citations

    def stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            docs = int(conn.execute("SELECT count(*) FROM docs").fetchone()[0])
            chunks = int(conn.execute("SELECT count(*) FROM chunks").fetchone()[0])
            vectors = int(conn.execute("SELECT count(*) FROM chunk_vectors").fetchone()[0])
        return {"docs": docs, "chunks": chunks, "vectors": vectors, "path": str(self.path)}


def index_file(settings: Any, path: Path) -> tuple[str, int, str]:
    """يفهرس ملف على الفهرس الافتراضي. بيرفع DocError لو الملف مش مقروء."""
    return open_index(settings).add(Path(path))


def open_index(settings: Any, embedder: Embedder | None = None) -> DocIndex:
    """الفهرس الافتراضي: `data/memory/docs.sqlite` جنب ملف الذاكرة."""
    path = Path(getattr(settings, "docs_index_path", Path(settings.data_dir) / "memory" / "docs.sqlite"))
    return DocIndex(path, embedder=embedder)


def _now() -> str:
    import time

    return time.strftime("%Y-%m-%dT%H:%M:%S")


def format_citations(citations: list[Citation], question: str = "") -> str:
    """نص جاهز للموديل: مقاطع + مصادرها، أو تصريح إنها مش في الملف."""
    if not citations:
        return (
            "مفيش حاجة في الملف بتجاوب على السؤال ده"
            + (f' ("{question}")' if question else "")
            + ". قول لصاحبك إن الإجابة مش موجودة في الملف، ومتكمّلش من عندك."
        )
    unsure = any(not citation.confident for citation in citations)
    header = (
        "دي أقرب مقاطع في الملف، بس مش متأكد إنها بتجاوب على السؤال. "
        "استخدمها بحرص، وقول لصاحبك إنك مش متأكد:"
        if unsure
        else "المقاطع اللي لقيتها في الملف (استخدمها هي بس):"
    )
    lines = [header]
    for citation in citations:
        lines.append(citation.render())
    lines.append(
        "لو الإجابة مش واضحة في المقاطع دي، قول إنها مش في الملف. "
        "وأي معلومة تقولها، اذكر جنبها الصفحة أو القسم."
    )
    return "\n\n".join(lines)
