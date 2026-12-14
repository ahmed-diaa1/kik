"""اختبارات بوابة الكورس: مخزن الأسرار، القراءة، والرفع بعد موافقة."""
from __future__ import annotations

from pathlib import Path

import pytest

from kik import lms as lms_mod
from kik.approvals import execute_pending
from kik.lms import (
    FakePortal,
    Item,
    PortalProfile,
    build_portal,
    is_his_own_file,
    load_profile,
    request_upload,
    save_profile,
)
from kik.secrets import SecretStore


def _db(settings):
    from kik.db import Database

    db = Database(settings.db_path)
    db.init()
    return db


def _profile():
    return PortalProfile(name="uni", base_url="https://lms.example.edu", kind="generic")


def test_secret_store_roundtrip(settings):
    store = SecretStore(settings)
    store.set("uni:ahmed", "s3cret-pass")
    assert store.get("uni:ahmed") == "s3cret-pass"
    assert "uni:ahmed" in store.describe()
    assert "s3cret-pass" not in store.describe()
    store.delete("uni:ahmed")
    assert store.get("uni:ahmed") == ""


def test_secret_file_is_not_world_readable(settings):
    store = SecretStore(settings)
    store.set("k", "v")
    if store.backend == "file":
        mode = oct(store.path.stat().st_mode)[-3:]
        assert mode in {"600", "060"}


def test_profile_roundtrip(settings):
    save_profile(settings, _profile())
    loaded = load_profile(settings, "uni")
    assert loaded is not None and loaded.base_url == "https://lms.example.edu"
    assert load_profile(settings, "nope") is None
    client, error = build_portal(settings, "nope")
    assert client is None and "مفيش بوابة" in error


def test_fake_portal_flow(settings, tmp_path):
    portal = FakePortal(_profile(), settings)
    ok, message = portal.login("ahmed", "pass")
    assert ok, message
    items, error = portal.fetch()
    assert not error and len(items) == 2
    target = tmp_path / "material.pdf"
    ok, message = portal.download(items[1], target)
    assert ok and target.exists()


def test_upload_only_from_his_folder(settings):
    uploads = Path(settings.workspace_dir) / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    his = uploads / "my-essay.pdf"
    his.write_bytes(b"%PDF")
    generated = Path(settings.workspace_dir) / "images" / "kik-made.png"
    generated.parent.mkdir(parents=True, exist_ok=True)
    generated.write_bytes(b"png")

    assert is_his_own_file(settings, his)
    assert not is_his_own_file(settings, generated)


def test_request_upload_refuses_kik_generated_file(settings):
    generated = Path(settings.workspace_dir) / "images" / "kik-made.png"
    generated.parent.mkdir(parents=True, exist_ok=True)
    generated.write_bytes(b"png")
    ok, message = request_upload(
        _db(settings), settings, "test", "uni", "واجب الشبكات", str(generated)
    )
    assert not ok
    assert "مجلد الرفع" in message


def test_request_upload_creates_pending(settings):
    uploads = Path(settings.workspace_dir) / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    his = uploads / "essay.pdf"
    his.write_bytes(b"%PDF")
    ok, pending_id = request_upload(
        _db(settings), settings, "test", "uni", "واجب الشبكات", str(his)
    )
    assert ok, pending_id
    pending = _db(settings).get_pending(pending_id)
    assert pending is not None and pending["kind"] == "lms_upload"
    assert pending["status"] == "pending"


def test_execute_upload_after_confirmation(settings, monkeypatch):
    uploads = Path(settings.workspace_dir) / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    his = uploads / "essay.pdf"
    his.write_bytes(b"%PDF")

    portal = FakePortal(_profile(), settings)
    monkeypatch.setattr(lms_mod, "build_portal", lambda s, name, portal=None: (portal_under_test, ""))
    portal_under_test = portal

    ok, pending_id = request_upload(
        _db(settings), settings, "test", "uni", "واجب الشبكات", str(his)
    )
    assert ok
    done, message = execute_pending(settings, _db(settings), pending_id)
    assert done, message
    assert portal.uploads == [("واجب الشبكات", "essay.pdf")]


def test_execute_upload_refuses_outside_folder(settings, monkeypatch):
    generated = Path(settings.workspace_dir) / "videos" / "kik.mp4"
    generated.parent.mkdir(parents=True, exist_ok=True)
    generated.write_bytes(b"mp4")

    portal = FakePortal(_profile(), settings)
    monkeypatch.setattr(lms_mod, "build_portal", lambda s, name, portal=None: (portal_under_test, ""))
    portal_under_test = portal

    db = _db(settings)
    from kik.approvals import request_action

    pending_id = request_action(
        db, "lms_upload", "test", "رفع", {"portal": "uni", "assignment": "واجب", "file": str(generated)}
    )
    done, message = execute_pending(settings, db, pending_id)
    assert not done and "مجلد الرفع" in message
    assert portal.uploads == []
