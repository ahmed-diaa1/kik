from __future__ import annotations

from dataclasses import replace

from kik.approvals import execute_pending
from kik.db import Database
from kik.stubs import StubGoogle


def _db(settings):
    db = Database(settings.db_path)
    db.init()
    return db


def test_disabled_by_default(call_tool, settings):
    text = call_tool(
        "request_purchase",
        item="كتاب شبكات",
        url="https://example.com/book",
        amount=250,
        currency="EGP",
    )
    assert "مقفول" in text
    assert "مفيش أي دفع" in text
    assert _db(settings).list_pending() == []


def test_enabled_records_but_never_pays(call_tool, settings):
    text = call_tool(
        "request_purchase",
        overrides={"enable_purchases": True},
        item="كتاب شبكات",
        url="https://example.com/book",
        amount=250,
        currency="EGP",
    )
    assert "act-" in text and "مش موصول" in text

    db = _db(settings)
    rows = db.list_pending()
    assert len(rows) == 1 and rows[0]["kind"] == "purchase"

    ok, message = execute_pending(settings, db, rows[0]["id"], StubGoogle())
    assert not ok
    assert "من غير أي دفع" in message
    assert db.get_pending(rows[0]["id"])["status"] == "blocked"


def test_empty_item_when_enabled(call_tool):
    text = call_tool(
        "request_purchase",
        overrides={"enable_purchases": True},
        item="  ",
        url="https://example.com",
        amount=10,
    )
    assert "اكتب اسم الحاجة" in text


def test_stub_tool_cannot_be_edited_by_agent():
    from kik.selfdev.protected import check_editable

    assert check_editable("src/kik/tools/purchase_tools.py") is not None
    assert check_editable("src/kik/tools/google_tools.py") is not None


def test_settings_flag_parsing(tmp_path, monkeypatch):
    from kik.config import load_settings

    monkeypatch.setenv("AD_AGENT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ENABLE_PURCHASES", "true")
    assert load_settings(load_env=False).enable_purchases is True
    monkeypatch.setenv("ENABLE_PURCHASES", "false")
    assert load_settings(load_env=False).enable_purchases is False


def test_voice_flag_parsing(tmp_path, monkeypatch):
    from kik.config import load_settings

    monkeypatch.setenv("AD_AGENT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("VOICE_REPLIES", "yes")
    assert load_settings(load_env=False).voice_replies is True


def test_google_settings_defaults(settings):
    assert settings.google_configured is False
    assert settings.google_token_path.name == "google_token.json"
