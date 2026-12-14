"""اختبارات الاسترجاع الهجين: FTS5 + متجهات، ورجوع للطريقة القديمة."""
from __future__ import annotations

import math

from kik.embeddings import HybridIndex, index_entries
from kik.life_memory import LifeMemory


class FakeEmbedder:
    model_name = "fake-e5"

    def __init__(self, dim: int = 32):
        self.dim = dim
        self.calls = 0

    def available(self):
        return True, self.model_name

    def embed(self, texts):
        self.calls += 1
        vectors = []
        for text in texts:
            vector = [0.0] * self.dim
            for index, char in enumerate(text[: self.dim * 3]):
                vector[index % self.dim] += ord(char) % 17
            norm = math.sqrt(sum(value * value for value in vector)) or 1.0
            vectors.append([value / norm for value in vector])
        return vectors


class BrokenEmbedder(FakeEmbedder):
    def available(self):
        return False, "مش متسطب"

    def embed(self, texts):
        return []


def test_index_upsert_and_fts(tmp_path):
    index = HybridIndex(tmp_path / "index.sqlite", embedder=BrokenEmbedder())
    index.upsert("life-1", "life", "المصروفات الشهرية زادت")
    hits = index.fts("المصروفات")
    assert hits and hits[0].entry_id == "life-1"


def test_vector_search_with_fake_embedder(tmp_path):
    index = HybridIndex(tmp_path / "index.sqlite", embedder=FakeEmbedder())
    index.upsert("life-1", "life", "المصروفات زادت")
    index.upsert("life-2", "life", "الامتحان يوم 20")
    hits = index.vector_search("المصروفات زادت", limit=2)
    assert hits and hits[0].entry_id == "life-1"


def test_hybrid_merges_both_sources(tmp_path):
    index = HybridIndex(tmp_path / "index.sqlite", embedder=FakeEmbedder())
    index.upsert("life-1", "life", "المصروفات زادت")
    index.upsert("life-2", "life", "الكلام عن المبلغ")
    hits = index.search("المصروفات", limit=2)
    assert hits and hits[0].entry_id in {"life-1", "life-2"}


def test_no_embedder_falls_back_to_fts(tmp_path):
    index = HybridIndex(tmp_path / "index.sqlite", embedder=BrokenEmbedder())
    index.upsert("life-1", "life", "المصروفات زادت")
    hits = index.search("المصروفات", limit=3)
    assert hits and hits[0].source == "fts"
    assert index.stats()["vectors"] == 0


def test_stats_reports_engine(tmp_path):
    index = HybridIndex(tmp_path / "index.sqlite", embedder=FakeEmbedder())
    index.upsert("life-1", "life", "حاجة")
    stats = index.stats()
    assert stats["entries"] == 1 and stats["vectors"] == 1
    assert stats["embedder"] == "fake-e5"


def test_remove_clears_everything(tmp_path):
    index = HybridIndex(tmp_path / "index.sqlite", embedder=FakeEmbedder())
    index.upsert("life-1", "life", "حاجة")
    index.remove("life-1")
    assert index.fts("حاجة") == []
    assert index.vector_search("حاجة") == []


def test_memory_uses_hybrid_and_falls_back(settings):
    memory = LifeMemory(settings, embedder=BrokenEmbedder())
    memory.add("life", "المصروفات الشهرية زادت")
    ok, entries = memory.recall("مصروفات")
    assert ok and entries


def test_memory_with_fake_embedder_finds_meaning(settings):
    memory = LifeMemory(settings, embedder=FakeEmbedder())
    memory.add("life", "الكلام عن المبلغ اللي دفعناه")
    ok, entries = memory.recall("المصروفات")
    assert ok and entries


def test_rebuild_index(settings):
    memory = LifeMemory(settings, embedder=FakeEmbedder())
    memory.add("life", "حاجة")
    ok, message = memory.rebuild_index()
    assert ok and "الفهرس" in message


def test_index_entries_helper(settings):
    memory = LifeMemory(settings, embedder=FakeEmbedder())
    memory.add("tasks", "شغل جاري")
    index = HybridIndex(settings.memory_dir / "idx2.sqlite", embedder=FakeEmbedder())
    assert index_entries(index, memory.all()) == 1


def test_candidates_keep_configured_model_first():
    from kik.embeddings import EMBED_FALLBACKS, Embedder

    embedder = Embedder(model_name="someone/custom-e5")
    chain = embedder._candidates()
    assert chain[0] == "someone/custom-e5"
    assert set(EMBED_FALLBACKS).issubset(set(chain))


def test_real_model_roundtrip(tmp_path, monkeypatch):
    """بيتخطّى تلقائيًا: محتاج fastembed + تحميل الموديل (نت)."""
    import os

    import pytest

    if os.getenv("KIK_REAL_EMBED") != "1":
        pytest.skip("KIK_REAL_EMBED=1 عشان تشغّل الاختبار ده")
    monkeypatch.delenv("KIK_NO_EMBEDDINGS", raising=False)
    from kik.embeddings import Embedder, HybridIndex

    embedder = Embedder()
    ok, note = embedder.available()
    assert ok, note
    index = HybridIndex(tmp_path / "real.sqlite", embedder=embedder)
    index.upsert("life-1", "life", "المصروفات الشهرية زادت الشهر ده")
    index.upsert("life-2", "life", "الامتحان يوم 20")
    hits = index.vector_search("فلوس كتير راحت", limit=2)
    assert hits and hits[0].entry_id == "life-1"


def test_normalize_arabic():
    from kik.embeddings import normalize_text

    assert normalize_text("الامتحان") == "امتحان"
    assert normalize_text("إبراهيم") == "ابراهيم"
    assert normalize_text("مُحَمَّد") == "محمد"
    assert normalize_text("المصروفات الشهرية") == "مصروفات شهريه"


def test_fts_matches_definite_article(tmp_path):
    index = HybridIndex(tmp_path / "i.sqlite", embedder=BrokenEmbedder())
    index.upsert("life-1", "life", "الامتحان يوم 20")
    assert index.fts("امتحان")


def test_gate_rejects_flat_scores(tmp_path):
    from kik.embeddings import Hit

    index = HybridIndex(tmp_path / "i.sqlite", embedder=BrokenEmbedder())
    flat = [Hit("a", 0.90, "vector"), Hit("b", 0.899, "vector"), Hit("c", 0.898, "vector")]
    assert index.gate(flat) == []


def test_gate_keeps_clear_winner(tmp_path):
    from kik.embeddings import Hit

    index = HybridIndex(tmp_path / "i.sqlite", embedder=BrokenEmbedder())
    clear = [Hit("a", 0.95, "vector"), Hit("b", 0.60, "vector")]
    assert [hit.entry_id for hit in index.gate(clear)] == ["a"]
