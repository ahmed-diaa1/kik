"""اختبارات العميل الحقيقي من غير نت: بنحط خدمة جوجل وهمية مكان الخدمة الحقيقية."""
from __future__ import annotations

import base64
from dataclasses import replace

import pytest

from kik import google_api
from kik.google_api import GoogleApiError, GoogleClient, _build_message, _extract_body
from kik.google_auth import GoogleAuthError, load_credentials, status


class _Request:
    def __init__(self, payload):
        self.payload = payload

    def execute(self):
        return self.payload


class _GmailMessages:
    def list(self, **kwargs):
        return _Request({"messages": [{"id": "m1"}, {"id": "m2"}]})

    def get(self, **kwargs):
        headers = {
            "headers": [
                {"name": "From", "value": "university@example.edu"},
                {"name": "To", "value": "me@example.com"},
                {"name": "Subject", "value": "موعد التسليم"},
                {"name": "Date", "value": "Mon, 14 Dec 2026"},
            ]
        }
        if kwargs.get("format") == "metadata":
            return _Request(
                {
                    "id": kwargs["id"],
                    "threadId": "t1",
                    "snippet": "مقتطف",
                    "payload": headers,
                }
            )
        body = base64.urlsafe_b64encode("نص الرسالة الكامل".encode()).decode()
        return _Request(
            {
                "id": kwargs["id"],
                "threadId": "t1",
                "payload": {
                    **headers,
                    "mimeType": "multipart/alternative",
                    "parts": [{"mimeType": "text/plain", "body": {"data": body}}],
                },
            }
        )

    def send(self, **kwargs):
        return _Request({"id": "sent-42"})


class _GmailDrafts:
    def create(self, **kwargs):
        return _Request({"id": "draft-42"})


class _GmailUsers:
    def messages(self):
        return _GmailMessages()

    def drafts(self):
        return _GmailDrafts()


class _GmailService:
    def users(self):
        return _GmailUsers()


class _Events:
    def list(self, **kwargs):
        return _Request(
            {
                "items": [
                    {
                        "id": "evt-1",
                        "summary": "محاضرة",
                        "start": {"dateTime": "2026-12-14T10:00:00+02:00"},
                        "end": {"dateTime": "2026-12-14T12:00:00+02:00"},
                        "attendees": [{"email": "a@b.com"}],
                    }
                ]
            }
        )

    def insert(self, **kwargs):
        return _Request({"id": "evt-9", "htmlLink": "https://calendar/evt-9"})


class _CalendarService:
    def events(self):
        return _Events()


class _Files:
    def list(self, **kwargs):
        return _Request({"files": [{"id": "f1", "name": "cv.pdf", "mimeType": "application/pdf"}]})

    def get(self, **kwargs):
        return _Request({"id": "f1", "name": "cv.pdf", "mimeType": "application/pdf"})

    def get_media(self, **kwargs):
        return _Request(b"%PDF-1.4 fake")

    def export_media(self, **kwargs):
        return _Request("نص المستند")


class _DriveService:
    def files(self):
        return _Files()


def _client(settings):
    client = GoogleClient(settings)
    client._services["gmail:v1"] = _GmailService()
    client._services["calendar:v3"] = _CalendarService()
    client._services["drive:v3"] = _DriveService()
    return client


def test_search_messages_parses_headers(settings):
    messages = _client(settings).search_messages("from:university", limit=2)
    assert len(messages) == 2
    assert messages[0]["from"] == "university@example.edu"
    assert messages[0]["subject"] == "موعد التسليم"
    assert messages[1]["id"] == "m2"


def test_get_message_extracts_plain_body(settings):
    message = _client(settings).get_message("m1")
    assert "نص الرسالة الكامل" in message["body"]
    assert message["subject"] == "موعد التسليم"


def test_send_message_returns_id(settings):
    result = _client(settings).send_message("a@b.com", "موضوع", "نص")
    assert result["message_id"] == "sent-42"


def test_create_draft_returns_id(settings):
    result = _client(settings).create_draft("a@b.com", "موضوع", "نص")
    assert result["draft_id"] == "draft-42"


def test_list_events(settings):
    events = _client(settings).list_events()
    assert events[0]["summary"] == "محاضرة"
    assert events[0]["attendees"] == ["a@b.com"]


def test_create_event(settings):
    result = _client(settings).create_event(
        "مذاكرة", "2026-12-14T10:00:00", "2026-12-14T11:00:00", attendees=["a@b.com"]
    )
    assert result["event_id"] == "evt-9"


def test_drive_list_and_download(settings, tmp_path):
    client = _client(settings)
    files = client.list_files(limit=1)
    assert files[0]["name"] == "cv.pdf"
    target = tmp_path / "cv.pdf"
    result = client.download_file("f1", target)
    assert target.exists() and result["bytes"] > 0


def test_drive_export_for_google_docs(settings, tmp_path):
    class DocsFiles(_Files):
        def get(self, **kwargs):
            return _Request(
                {"id": "d1", "name": "مستند", "mimeType": "application/vnd.google-apps.document"}
            )

    class DocsService:
        def files(self):
            return DocsFiles()

    client = GoogleClient(settings)
    client._services["drive:v3"] = DocsService()
    target = tmp_path / "doc"
    result = client.download_file("d1", target)
    assert result["path"].endswith(".txt")
    assert "نص المستند" in (tmp_path / "doc.txt").read_text(encoding="utf-8")


def test_build_message_is_valid_mime():
    raw = _build_message("a@b.com", "موضوع", "نص الرسالة")["raw"]
    decoded = base64.urlsafe_b64decode(raw).decode("utf-8", errors="replace")
    assert "a@b.com" in decoded
    assert "Subject:" in decoded


def test_extract_body_from_html_only():
    payload = {
        "mimeType": "text/html",
        "body": {"data": base64.urlsafe_b64encode("<p>مرحبا</p>".encode()).decode()},
    }
    assert "مرحبا" in _extract_body(payload)


def test_missing_credentials_gives_clear_error(settings):
    client = GoogleClient(settings)
    with pytest.raises(GoogleAuthError) as caught:
        client._service("gmail", "v1")
    assert "GOOGLE_CLIENT_ID" in str(caught.value)


def test_status_without_token(settings):
    configured = replace(settings, google_client_id="id", google_client_secret="secret")
    assert "google-login" in status(configured)
    with pytest.raises(GoogleAuthError):
        load_credentials(configured)


def test_http_error_becomes_arabic_message(settings):
    class Broken:
        def execute(self):
            raise RuntimeError("boom")

    client = GoogleClient(settings)
    with pytest.raises(GoogleApiError) as caught:
        client._call(lambda **kwargs: Broken())
    assert "جوجل رجع خطأ" in str(caught.value)


def test_strip_html_helper():
    assert "نص" in google_api._strip_html("<b>نص</b>")
