"""استرجاع هجين للذاكرة: FTS5 + embeddings، مع رجوع للطريقة القديمة.

الطبقات:
1. **FTS5** (مكتبة sqlite القياسية): بحث بالكلمات، موجود دايمًا. النص بيتخزن
   في الفهرس بشكل مطبّع (من غير تشكيل، والـ"ال" التعريف مشيلة) عشان البحث
   بالعربي يلاقي "امتحان" جوه "الامتحان".
2. **embeddings** (fastembed + multilingual-e5-small): بحث بالمعنى. بيتفعّل
   بس لو المكتبة متسطبة والموديل موجود. المتجهات بتتخزن في نفس ملف SQLite
   في `data/memory/index.sqlite`.
3. **الطريقة القديمة** (كلمات + مرادفات): لو مفيش embeddings، أو حصل أي خطأ.

الدمج: Reciprocal Rank Fusion — بياخد ترتيب النتيجتين ويدمجهم، مش بيجمع
درجات من مقاييس مختلفة.

بوابة الثقة: نتيجة المتجهات بتتقبل بس لو أفضل نتيجة باينة عن باقي النتايج.
من غير البوابة دي، أي سؤال بيرجع "أقرب" إدخال حتى لو مالوش علاقة.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

DISABLE_ENV = "KIK_NO_EMBEDDINGS"
EMBED_MODEL = os.getenv("EMBED_MODEL", "intfloat/multilingual-e5-small")

# موديلات بديلة لو اللي فوق مش مدعوم في نسخة fastembed المستطبة.
EMBED_FALLBACKS = (
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    "sentence-transformers/paraphrase-multilingual-mpnet-base-v2",
)

# موديلات ONNX مش موجودة جوه fastembed، بنسجّلها بنفسنا.
CUSTOM_MODELS: dict[str, dict[str, Any]] = {
    "intfloat/multilingual-e5-small": {
        "hf": "Xenova/multilingual-e5-small",
        "model_file": "onnx/model_int8.onnx",
        "dim": 384,
        "size_in_gb": 0.12,
        "license": "mit",
    },
}

VECTOR_DIM_FALLBACK = 384
RRF_K = 60
# أقل درجة تشابه تتقبل من مسار المتجهات (موديلات e5 درجاتها عالية ومتقاربة).
FLOOR_E5 = float(os.getenv("EMBED_FLOOR", "0.82"))
FLOOR_OTHER = float(os.getenv("EMBED_FLOOR_OTHER", "0.45"))
# أقل فرق بين أفضل نتيجة ومتوسط النتايج عشان نعتبر إن فيه دليل معنوي.
MARGIN = float(os.getenv("EMBED_MARGIN", "0.01"))
# مسافة تحت أفضل نتيجة: أي حاجة أبعد من كده بتتشال (نتايج ضعيفة مش بتلخبط الترتيب).
WINDOW_E5 = float(os.getenv("EMBED_WINDOW", "0.10"))
WINDOW_OTHER = float(os.getenv("EMBED_WINDOW_OTHER", "0.25"))

SCHEMA_VERSION = 2


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


_DIACRITICS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
_AR_MAP = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ى": "ي",
        "ة": "ه",
        "ؤ": "و",
        "ئ": "ي",
        "ﻻ": "لا",
    }
)
_SPLIT = re.compile(r"[^0-9A-Za-z\u0600-\u06FF]+")


def normalize_text(text: str) -> str:
    """تطبيع بسيط للعربي والإنجليزي: من غير تشكيل، و"ال" التعريف مشيلة."""
    clean = _DIACRITICS.sub("", text or "").translate(_AR_MAP).lower()
    tokens: list[str] = []
    for token in _SPLIT.split(clean):
        if not token:
            continue
        if len(token) > 3 and token.startswith("ال"):
            token = token[2:]
        tokens.append(token)
    return " ".join(tokens)


@dataclass
class Hit:
    entry_id: str
    score: float
    source: str  # fts | vector | fts+vector


class Embedder:
    """غلاف حوالين fastembed. أي مشكلة = مفيش متجهات، والطريقة القديمة بتشتغل."""

    def __init__(self, model_name: str = EMBED_MODEL):
        self.model_name = model_name
        self.active_model = model_name
        self._model: Any = None
        self._failed = ""

    # ---------- التوفر ----------
    def available(self) -> tuple[bool, str]:
        if os.getenv(DISABLE_ENV) == "1":
            self._failed = f"الـ embeddings مقفولة ({DISABLE_ENV}=1)"
            return False, self._failed
        if self._model is not None:
            return True, self.active_model
        if self._failed:
            return False, self._failed
        try:
            from fastembed import TextEmbedding  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            self._failed = (
                f"fastembed مش متسطب ({type(exc).__name__}). "
                "سطّبه: pip install -r requirements-embeddings.txt"
            )
            return False, self._failed
        return True, self.model_name

    # ---------- التحميل ----------
    def _candidates(self) -> list[str]:
        chain = [self.model_name]
        for name in EMBED_FALLBACKS:
            if name not in chain:
                chain.append(name)
        return chain

    @staticmethod
    def _register_custom(name: str) -> bool:
        """بيسجّل موديل ONNX مش موجود في fastembed. بيرجع True لو اتسجّل."""
        spec = CUSTOM_MODELS.get(name)
        if not spec:
            return False
        from fastembed import TextEmbedding
        from fastembed.common.model_description import ModelSource, PoolingType

        try:
            TextEmbedding.add_custom_model(
                model=name,
                pooling=PoolingType.MEAN,
                normalization=True,
                sources=ModelSource(hf=spec["hf"]),
                dim=spec["dim"],
                model_file=spec["model_file"],
                description=f"{name} (onnx)",
                license=spec.get("license", ""),
                size_in_gb=spec.get("size_in_gb", 0.0),
            )
            return True
        except Exception:  # noqa: BLE001 - مسجّل قبل كده أو نسخة مختلفة
            return True

    def _load(self):
        if self._model is not None:
            return self._model
        from fastembed import TextEmbedding

        errors = []
        for name in self._candidates():
            try:
                self._register_custom(name)
                self._model = TextEmbedding(model_name=name)
                self.active_model = name
                return self._model
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{name}: {type(exc).__name__}")
        raise RuntimeError("مفيش موديل embeddings اشتغل (" + "؛ ".join(errors) + ")")

    # ---------- الترميز ----------
    def _uses_prefixes(self) -> bool:
        return "e5" in self.active_model.lower()

    def embed(self, texts: list[str]) -> list[list[float]]:
        ok, _ = self.available()
        if not ok or not texts:
            return []
        try:
            model = self._load()
            return [list(map(float, vector)) for vector in model.embed(texts)]
        except Exception as exc:  # noqa: BLE001
            self._failed = f"embeddings فشلت: {type(exc).__name__}: {str(exc)[:120]}"
            return []

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        if self._uses_prefixes():
            texts = [f"passage: {text}" for text in texts]
        return self.embed(texts)

    def embed_query(self, text: str) -> list[float]:
        if self._uses_prefixes():
            text = f"query: {text}"
        vectors = self.embed([text])
        return vectors[0] if vectors else []

    def floor(self) -> float:
        return FLOOR_E5 if self._uses_prefixes() else FLOOR_OTHER

    def window(self) -> float:
        return WINDOW_E5 if self._uses_prefixes() else WINDOW_OTHER


class HybridIndex:
    """فهرس SQLite واحد للذاكرة: نصوص + FTS5 + متجهات."""

    def __init__(self, path: Path, embedder: Embedder | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.embedder = embedder or Embedder()
        self._vec_extension = self._try_sqlite_vec()
        self._init()

    # ---------- الإعداد ----------
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path))
        conn.row_factory = sqlite3.Row
        return conn

    def _try_sqlite_vec(self) -> bool:
        try:
            import sqlite_vec  # noqa: F401

            conn = sqlite3.connect(":memory:")
            conn.enable_load_extension(True)
            sqlite_vec.load(conn)
            conn.close()
            return True
        except Exception:  # noqa: BLE001
            return False

    def _init(self) -> None:
        with self._connect() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version != SCHEMA_VERSION:
                # الفهرس كاش: لو الشكل قديم بنمسحه ونبنيه من الملفات تاني.
                for table in ("entries", "entries_fts", "vectors"):
                    conn.execute(f"DROP TABLE IF EXISTS {table}")
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS entries("
                " id TEXT PRIMARY KEY, kind TEXT, text TEXT, hash TEXT, updated TEXT)"
            )
            conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS entries_fts USING fts5("
                " id UNINDEXED, norm, tokenize='unicode61')"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS vectors("
                " id TEXT PRIMARY KEY, dim INTEGER, vector BLOB, model TEXT)"
            )
            conn.commit()

    # ---------- كتابة ----------
    def upsert(self, entry_id: str, kind: str, text: str, updated: str = "") -> None:
        digest = _hash(text)
        with self._connect() as conn:
            row = conn.execute("SELECT hash FROM entries WHERE id = ?", (entry_id,)).fetchone()
            if row is not None and row["hash"] == digest:
                return
            conn.execute(
                "INSERT OR REPLACE INTO entries(id, kind, text, hash, updated) VALUES(?,?,?,?,?)",
                (entry_id, kind, text, digest, updated),
            )
            conn.execute("DELETE FROM entries_fts WHERE id = ?", (entry_id,))
            conn.execute(
                "INSERT INTO entries_fts(id, norm) VALUES(?,?)",
                (entry_id, normalize_text(text)),
            )
            conn.commit()

        vectors = getattr(self.embedder, "embed_passages", self.embedder.embed)([text])
        if vectors:
            self._store_vector(entry_id, vectors[0])

    def _store_vector(self, entry_id: str, vector: list[float]) -> None:
        payload = json.dumps(vector, separators=(",", ":")).encode("utf-8")
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO vectors(id, dim, vector, model) VALUES(?,?,?,?)",
                (entry_id, len(vector), payload, self.embedder.model_name),
            )
            conn.commit()

    def remove(self, entry_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
            conn.execute("DELETE FROM entries_fts WHERE id = ?", (entry_id,))
            conn.execute("DELETE FROM vectors WHERE id = ?", (entry_id,))
            conn.commit()

    # ---------- بحث ----------
    def _match_query(self, query: str) -> str:
        tokens = [token for token in normalize_text(query).split() if token]
        # بادئة (*) عشان "امتحان" تلاقي "امتحانات" و"امتحانك".
        return " OR ".join(f'"{token}"*' for token in tokens[:12])

    def fts(self, query: str, limit: int = 20) -> list[Hit]:
        match = self._match_query(query)
        if not match:
            return []
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT id, bm25(entries_fts) AS rank FROM entries_fts"
                    " WHERE entries_fts MATCH ? ORDER BY rank LIMIT ?",
                    (match, limit),
                ).fetchall()
        except sqlite3.Error:
            return []
        return [Hit(row["id"], 1.0 / (1 + abs(row["rank"] or 0)), "fts") for row in rows]

    def vector_search(self, query: str, limit: int = 20) -> list[Hit]:
        get_vector = getattr(self.embedder, "embed_query", None)
        target = get_vector(query) if get_vector else (self.embedder.embed([query]) or [None])[0]
        if not target:
            return []
        scored: list[Hit] = []
        with self._connect() as conn:
            rows = conn.execute("SELECT id, vector FROM vectors").fetchall()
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
            scored.append(Hit(row["id"], dot / norm, "vector"))
        scored.sort(key=lambda hit: hit.score, reverse=True)
        return scored[:limit]

    def gate(self, hits: list[Hit]) -> list[Hit]:
        """بوابة الثقة: لازم أفضل نتيجة تبقى فوق الأرضية وباينة عن المتوسط."""
        if not hits:
            return []
        floor = getattr(self.embedder, "floor", lambda: FLOOR_OTHER)()
        best = hits[0].score
        mean = sum(hit.score for hit in hits) / len(hits)
        if best < floor:
            return []
        if len(hits) > 1 and (best - mean) < MARGIN:
            return []
        window = getattr(self.embedder, "window", lambda: WINDOW_OTHER)()
        cutoff = max(floor, best - window)
        return [hit for hit in hits if hit.score >= cutoff]

    def search(self, query: str, limit: int = 5) -> list[Hit]:
        """دمج FTS5 والمتجهات بـ RRF. بيرجع قايمة مرتّبة."""
        lexical = self.fts(query, limit=limit * 4)
        semantic = self.gate(self.vector_search(query, limit=limit * 4))
        if not semantic:
            return lexical[:limit]
        scores: dict[str, float] = {}
        sources: dict[str, str] = {}
        for rank, hit in enumerate(lexical, start=1):
            scores[hit.entry_id] = scores.get(hit.entry_id, 0.0) + 1 / (RRF_K + rank)
            sources[hit.entry_id] = "fts"
        for rank, hit in enumerate(semantic, start=1):
            scores[hit.entry_id] = scores.get(hit.entry_id, 0.0) + 1 / (RRF_K + rank)
            sources[hit.entry_id] = "fts+vector" if hit.entry_id in sources else "vector"
        ranked = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)[:limit]
        return [Hit(entry_id, score, sources.get(entry_id, "fts")) for entry_id, score in ranked]

    def stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            entries = conn.execute("SELECT count(*) AS n FROM entries").fetchone()["n"]
            vectors = conn.execute("SELECT count(*) AS n FROM vectors").fetchone()["n"]
        ok, note = self.embedder.available()
        active = getattr(self.embedder, "active_model", self.embedder.model_name)
        return {
            "entries": entries,
            "vectors": vectors,
            "embedder": active if ok else note,
            "sqlite_vec": self._vec_extension,
            "path": str(self.path),
        }


def index_entries(index: HybridIndex, entries: Iterable[Any]) -> int:
    """بيحدّث الفهرس من إدخالات الذاكرة. بيرجع عدد اللي اتكتب."""
    count = 0
    for entry in entries:
        text = getattr(entry, "text", "")
        entry_id = getattr(entry, "id", "")
        if not entry_id or not text:
            continue
        index.upsert(entry_id, getattr(entry, "kind", ""), text, getattr(entry, "date", ""))
        count += 1
    return count
