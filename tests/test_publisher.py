"""اختبارات النشر المجدول: طابور دائم، موافقة أول هدف، retry، وضربة ضايعة."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from kik.publisher import (
    FolderUploader,
    PublishItem,
    PublishStore,
    Publisher,
    StubUploader,
    fire_publish,
)


def _file(settings, name="week1.pdf") -> Path:
    path = Path(settings.workspace_dir) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-fake")
    return path


def _publisher(settings, uploader=None) -> Publisher:
    return Publisher(settings, uploader=uploader or StubUploader(), sleep=lambda seconds: None)


def _when(minutes: int = 30) -> str:
    return (datetime.now() + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def test_add_requires_existing_files(settings):
    publisher = _publisher(settings)
    ok, message = publisher.add("uni", [str(Path(settings.workspace_dir) / "nope.pdf")], _when())
    assert not ok and "مفيش ملفات" in message


def test_first_target_needs_approval(settings):
    publisher = _publisher(settings)
    ok, message = publisher.add("uni", [str(_file(settings))], _when())
    assert ok and "مستني موافقة" in message
    item = publisher.store.load()[0]
    assert item.status == "waiting_approval"

    ok, message = publisher.fire(item.id)
    assert not ok and "موافقة" in message

    ok, message = publisher.approve(item.id)
    assert ok
    assert publisher.store.get(item.id).status == "queued"
    # المرة التانية على نفس الهدف مابتحتاجش موافقة
    ok, message = publisher.add("uni", [str(_file(settings))], _when(60))
    assert ok and "مستني موافقة" not in message


def test_fire_success(settings):
    uploader = StubUploader()
    publisher = _publisher(settings, uploader)
    publisher.store.approve_target("uni")
    ok, _ = publisher.add("uni", [str(_file(settings))], _when())
    item = publisher.store.load()[0]
    ok, message = publisher.fire(item.id)
    assert ok, message
    assert publisher.store.get(item.id).status == "sent"
    assert uploader.calls == [item.id]


def test_retry_then_success(settings):
    uploader = StubUploader(fail_times=2)
    publisher = _publisher(settings, uploader)
    publisher.store.approve_target("uni")
    publisher.add("uni", [str(_file(settings))], _when())
    item = publisher.store.load()[0]
    ok, message = publisher.fire(item.id)
    assert ok, message
    assert len(uploader.calls) == 3
    assert publisher.store.get(item.id).attempts == 3


def test_retry_exhausted_marks_failed(settings):
    uploader = StubUploader(fail_times=9)
    publisher = _publisher(settings, uploader)
    publisher.store.approve_target("uni")
    publisher.add("uni", [str(_file(settings))], _when())
    item = publisher.store.load()[0]
    ok, message = publisher.fire(item.id)
    assert not ok and "فشل" in message
    saved = publisher.store.get(item.id)
    assert saved.status == "failed" and saved.last_error
    actions = [row["action"] for row in publisher.store.recent_log(10)]
    assert "failed" in actions


def test_missed_fire_is_marked_and_reported(settings):
    publisher = _publisher(settings)
    publisher.store.approve_target("uni")
    past = (datetime.now() - timedelta(hours=2)).isoformat(timespec="seconds")
    publisher.add("uni", [str(_file(settings))], past)
    late = publisher.check_missed()
    assert len(late) == 1
    assert publisher.store.load()[0].status == "missed"


def test_resume_returns_queued_items(settings):
    publisher = _publisher(settings)
    publisher.store.approve_target("uni")
    publisher.add("uni", [str(_file(settings))], _when(45))
    assert len(publisher.resume()) == 1


def test_add_week(settings):
    publisher = _publisher(settings)
    publisher.store.approve_target("uni")
    rows = [
        {"target": "uni", "files": [str(_file(settings, f"w{i}.pdf"))], "when": _when(60 + i)}
        for i in range(3)
    ]
    ok, message = publisher.add_week(rows)
    assert ok, message
    assert "3" in message
    assert len(publisher.store.load()) == 3


def test_edit_and_cancel(settings):
    publisher = _publisher(settings)
    publisher.store.approve_target("uni")
    publisher.add("uni", [str(_file(settings))], _when())
    item = publisher.store.load()[0]
    ok, _ = publisher.edit(item.id, when=_when(120))
    assert ok
    ok, message = publisher.cancel(item.id)
    assert ok and "اتلغى" in message
    assert publisher.store.get(item.id).status == "cancelled"


def test_folder_uploader_copies(settings, tmp_path):
    publisher = Publisher(settings, uploader=FolderUploader(str(tmp_path / "out")), sleep=lambda s: None)
    publisher.store.approve_target("uni", folder=str(tmp_path / "out"))
    source = _file(settings)
    publisher.add("uni", [str(source)], _when())
    item = publisher.store.load()[0]
    ok, message = publisher.fire(item.id)
    assert ok, message
    assert (tmp_path / "out" / source.name).exists()


def test_fire_publish_notifies_inbox(settings, monkeypatch, tmp_path):
    monkeypatch.setenv("OWNER_TELEGRAM_ID", "123456789")
    monkeypatch.setenv("AD_AGENT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENT_MODEL", "stub")
    from kik.config import load_settings

    active = load_settings(load_env=False)
    active.ensure_dirs()
    store = PublishStore(active)
    store.approve_target("uni", folder=str(tmp_path / "out"))
    source = Path(active.workspace_dir) / "f.pdf"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"%PDF")
    store.save(
        [
            PublishItem(
                id="pub-test1",
                target="uni",
                when=_when(),
                files=[str(source)],
                status="queued",
            )
        ]
    )
    assert fire_publish("pub-test1", str(active.db_path))

    from kik.db import Database

    db = Database(active.db_path)
    db.init()
    inbox = db.pending_inbox()
    assert inbox and "النشر نجح" in inbox[0]["prompt"]
