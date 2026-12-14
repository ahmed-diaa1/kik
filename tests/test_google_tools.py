from __future__ import annotations

import json

from kik.db import Database
from kik.stubs import StubGoogle


def _pending(settings):
    db = Database(settings.db_path)
    db.init()
    return db


def test_google_status_without_config(call_tool):
    text = call_tool("google_status", google=StubGoogle())
    assert "GOOGLE_CLIENT_ID" in text


def test_gmail_search_formats_and_records(call_tool):
    stub = StubGoogle()
    text = call_tool("gmail_search", google=stub, query="from:university", limit=3)
    assert "موعد تسليم المشروع" in text
    assert stub.calls[0][0] == "search_messages"
    assert stub.calls[0][1]["query"] == "from:university"


def test_gmail_read_returns_body(call_tool):
    text = call_tool("gmail_read", google=StubGoogle(), message_id="msg-1")
    assert "التسليم يوم الخميس" in text


def test_calendar_list(call_tool):
    text = call_tool("calendar_list", google=StubGoogle(), limit=3)
    assert "محاضرة الشبكات" in text


def test_drive_list(call_tool):
    text = call_tool("drive_list", google=StubGoogle(), limit=3)
    assert "lecture-notes.pdf" in text


def test_drive_download_writes_file(call_tool, settings):
    stub = StubGoogle()
    text = call_tool("drive_download", google=stub, file_id="file-1", filename="notes.pdf")
    assert "اتنزّل" in text
    assert (settings.workspace_dir / "downloads" / "notes.pdf").exists()


def test_gmail_send_needs_confirmation_and_sends_nothing(call_tool, settings):
    stub = StubGoogle()
    text = call_tool(
        "gmail_send",
        google=stub,
        to="friend@example.com",
        subject="تجربة",
        body="محتوى",
    )
    assert "/confirm act-" in text
    assert "friend@example.com" in text
    assert stub.sent() == [], "الإيميل اتبعت من غير موافقة!"

    db = _pending(settings)
    rows = db.list_pending()
    assert len(rows) == 1
    assert rows[0]["kind"] == "gmail_send"
    payload = json.loads(rows[0]["payload"])
    assert payload["to"] == "friend@example.com"


def test_gmail_send_rejects_bad_address(call_tool):
    text = call_tool("gmail_send", google=StubGoogle(), to="not-an-email", subject="x", body="y")
    assert "المستلم مش مظبوط" in text


def test_gmail_draft_is_gated_too(call_tool, settings):
    stub = StubGoogle()
    text = call_tool("gmail_draft", google=stub, to="a@b.com", subject="s", body="b")
    assert "/confirm act-" in text
    assert not [call for call in stub.calls if call[0] == "create_draft"]
    assert _pending(settings).list_pending()[0]["kind"] == "gmail_draft"


def test_calendar_create_is_gated(call_tool, settings):
    stub = StubGoogle()
    text = call_tool(
        "calendar_create_event",
        google=stub,
        summary="مذاكرة",
        start_iso="2026-12-14T10:00:00",
        end_iso="2026-12-14T11:00:00",
        attendees=["friend@example.com"],
    )
    assert "/confirm act-" in text
    assert stub.created_events() == []
    assert _pending(settings).list_pending()[0]["kind"] == "calendar_event"


def test_google_tool_without_client(settings):
    """لو العميل مش موجود، الأداة تقول كده وماتوقعش."""
    from dataclasses import replace

    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        TextPart,
        ToolCallPart,
        ToolReturnPart,
    )
    from pydantic_ai.models.function import FunctionModel

    from kik.agent_factory import build_agent, build_deps

    def script(messages, info):
        returns = [
            part
            for message in messages
            if isinstance(message, ModelRequest)
            for part in message.parts
            if isinstance(part, ToolReturnPart)
        ]
        if returns:
            return ModelResponse(parts=[TextPart(str(returns[0].content))])
        return ModelResponse(
            parts=[ToolCallPart("gmail_search", {"query": "x"}, tool_call_id="t1")]
        )

    deps = build_deps(settings, with_scheduler=False)
    deps.google = None
    agent = build_agent(settings, model=FunctionModel(script))
    result = agent.run_sync("x", deps=replace(deps, chat_id="t"))
    assert "جوجل مش متاح" in str(result.output)
