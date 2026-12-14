from __future__ import annotations

import subprocess

from kik.memory import MemoryStore


def _store(tmp_path):
    store = MemoryStore(tmp_path / "memory")
    store.init()
    return store


def test_init_creates_index(tmp_path):
    store = _store(tmp_path)
    assert (store.root / "MEMORY.md").exists()
    assert (store.root / "notes").is_dir()


def test_remember_and_recall(tmp_path):
    store = _store(tmp_path)
    path = store.remember("صاحب الحساب بيحب القهوة السادة", tag="prefs")
    assert path.exists()
    assert "القهوة" in (store.root / "MEMORY.md").read_text(encoding="utf-8")
    hits = store.recall("قهوة")
    assert hits and hits[0]["file"] == path.name


def test_recall_empty_when_no_match(tmp_path):
    store = _store(tmp_path)
    store.remember("حاجة عن السيرفر", tag="ops")
    assert store.recall("طبخ") == []


def test_write_note_updates_same_file(tmp_path):
    store = _store(tmp_path)
    first = store.write_note("الحالة", "نسخة 1")
    second = store.write_note("الحالة", "نسخة 2")
    assert first == second
    assert "نسخة 2" in second.read_text(encoding="utf-8")


def test_stats(tmp_path):
    store = _store(tmp_path)
    store.remember("ملاحظة أولى")
    store.remember("ملاحظة تانية")
    assert store.stats()["notes"] == 2


def test_git_commit_created(tmp_path):
    store = _store(tmp_path)
    if not store._ensure_git():
        import pytest

        pytest.skip("git مش متاح في البيئة دي")
    store.remember("ملاحظة بتتكتب في git")
    log = subprocess.run(
        ["git", "-C", str(store.root), "log", "--oneline"],
        capture_output=True,
        text=True,
    )
    assert "memory:" in log.stdout
