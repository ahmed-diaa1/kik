"""غلاف رفيع فوق Google APIs: جيميل، كالندر، درايف.

كل الدوال بترجع dict بسيط أو بترمي GoogleApiError برسالة عربي مفهومة.
مفيش أي إرسال أو تعديل بيحصل من هنا لوحده: ده بيحصل بعد موافقة صاحبك من الشات.
"""
from __future__ import annotations

import base64
import re
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from .config import Settings
from .google_auth import GoogleAuthError, load_credentials

MAX_BODY_CHARS = 8000


class GoogleApiError(RuntimeError):
    pass


def _strip_html(html: str) -> str:
    html = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", html)
    text = re.sub(r"&nbsp;", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def _b64decode(data: str) -> str:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding).decode("utf-8", errors="replace")


def _header(headers: list[dict], name: str) -> str:
    for header in headers or []:
        if header.get("name", "").lower() == name.lower():
            return header.get("value", "")
    return ""


def _extract_body(payload: dict) -> str:
    """بيدور على أول جزء text/plain، ولو مفيش بياخد html ويحوّله."""
    plain, html = "", ""

    def walk(part: dict) -> None:
        nonlocal plain, html
        mime = part.get("mimeType", "")
        body = part.get("body", {})
        data = body.get("data")
        if data:
            if mime == "text/plain" and not plain:
                plain = _b64decode(data)
            elif mime == "text/html" and not html:
                html = _b64decode(data)
        for child in part.get("parts", []) or []:
            walk(child)

    walk(payload or {})
    text = plain or _strip_html(html)
    return text[:MAX_BODY_CHARS]


def _build_message(to: str, subject: str, body: str, cc: str = "") -> dict:
    message = EmailMessage()
    message["To"] = to
    if cc:
        message["Cc"] = cc
    message["Subject"] = subject
    message.set_content(body)
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
    return {"raw": raw}


class GoogleClient:
    """العميل الحقيقي. بيبني الخدمات مرة واحدة ويستخدمها بعد كده."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._services: dict[str, Any] = {}

    # ---------- خدمات ----------
    def _service(self, name: str, version: str):
        key = f"{name}:{version}"
        if key in self._services:
            return self._services[key]
        try:
            from googleapiclient.discovery import build
        except ImportError as exc:  # noqa: BLE001
            raise GoogleApiError(
                "مكتبات جوجل مش متسطبة. شغّل: pip install -r requirements.txt"
            ) from exc

        credentials = load_credentials(self.settings)
        service = build(name, version, credentials=credentials, cache_discovery=False)
        self._services[key] = service
        return service

    def _call(self, function, **kwargs) -> Any:
        try:
            return function(**kwargs).execute()
        except GoogleAuthError:
            raise
        except Exception as exc:  # noqa: BLE001 - أخطاء جوجل بترجع نص للوكيل
            status = getattr(getattr(exc, "resp", None), "status", None)
            if status in (401, 403):
                raise GoogleApiError(
                    "جوجل رفض الصلاحية. جرب تعمل google-login تاني، وتأكد إن "
                    "الأكونت مضاف كـ Test user في شاشة الموافقة."
                ) from exc
            raise GoogleApiError(f"جوجل رجع خطأ: {type(exc).__name__}: {exc}") from exc

    # ---------- جيميل ----------
    def search_messages(self, query: str, limit: int = 5) -> list[dict]:
        service = self._service("gmail", "v1")
        result = self._call(
            service.users().messages().list,
            userId="me",
            q=query or "",
            maxResults=max(1, min(int(limit or 5), 20)),
        )
        out = []
        for item in result.get("messages", []) or []:
            detail = self._call(
                service.users().messages().get,
                userId="me",
                id=item["id"],
                format="metadata",
                metadataHeaders=["From", "Subject", "Date"],
            )
            headers = detail.get("payload", {}).get("headers", [])
            out.append(
                {
                    "id": detail.get("id", item["id"]),
                    "thread_id": detail.get("threadId", ""),
                    "from": _header(headers, "From"),
                    "subject": _header(headers, "Subject"),
                    "date": _header(headers, "Date"),
                    "snippet": detail.get("snippet", ""),
                }
            )
        return out

    def get_message(self, message_id: str) -> dict:
        service = self._service("gmail", "v1")
        detail = self._call(
            service.users().messages().get, userId="me", id=message_id, format="full"
        )
        payload = detail.get("payload", {})
        headers = payload.get("headers", [])
        return {
            "id": detail.get("id", message_id),
            "thread_id": detail.get("threadId", ""),
            "from": _header(headers, "From"),
            "to": _header(headers, "To"),
            "subject": _header(headers, "Subject"),
            "date": _header(headers, "Date"),
            "body": _extract_body(payload),
        }

    def create_draft(self, to: str, subject: str, body: str, cc: str = "") -> dict:
        service = self._service("gmail", "v1")
        result = self._call(
            service.users().drafts().create,
            userId="me",
            body={"message": _build_message(to, subject, body, cc)},
        )
        return {"draft_id": result.get("id", ""), "to": to, "subject": subject}

    def send_message(self, to: str, subject: str, body: str, cc: str = "") -> dict:
        service = self._service("gmail", "v1")
        result = self._call(
            service.users().messages().send,
            userId="me",
            body=_build_message(to, subject, body, cc),
        )
        return {"message_id": result.get("id", ""), "to": to, "subject": subject}

    # ---------- كالندر ----------
    def list_events(self, limit: int = 10, days_ahead: int = 14) -> list[dict]:
        service = self._service("calendar", "v3")
        now = datetime.now(timezone.utc)
        result = self._call(
            service.events().list,
            calendarId="primary",
            timeMin=now.isoformat(),
            timeMax=(now + timedelta(days=max(1, int(days_ahead or 14)))).isoformat(),
            singleEvents=True,
            orderBy="startTime",
            maxResults=max(1, min(int(limit or 10), 30)),
        )
        out = []
        for item in result.get("items", []) or []:
            start = item.get("start", {})
            end = item.get("end", {})
            out.append(
                {
                    "id": item.get("id", ""),
                    "summary": item.get("summary", "(بدون عنوان)"),
                    "start": start.get("dateTime") or start.get("date", ""),
                    "end": end.get("dateTime") or end.get("date", ""),
                    "location": item.get("location", ""),
                    "attendees": [a.get("email", "") for a in item.get("attendees", []) or []],
                }
            )
        return out

    def create_event(
        self,
        summary: str,
        start_iso: str,
        end_iso: str,
        description: str = "",
        attendees: list[str] | None = None,
        location: str = "",
    ) -> dict:
        service = self._service("calendar", "v3")
        body: dict[str, Any] = {
            "summary": summary,
            "description": description,
            "location": location,
            "start": {"dateTime": start_iso, "timeZone": self.settings.timezone},
            "end": {"dateTime": end_iso, "timeZone": self.settings.timezone},
        }
        emails = [a.strip() for a in (attendees or []) if a and "@" in a]
        if emails:
            body["attendees"] = [{"email": email} for email in emails]
        result = self._call(
            service.events().insert,
            calendarId="primary",
            body=body,
            sendUpdates="all" if emails else "none",
        )
        return {
            "event_id": result.get("id", ""),
            "summary": summary,
            "start": start_iso,
            "link": result.get("htmlLink", ""),
        }

    # ---------- درايف ----------
    def list_files(self, query: str = "", limit: int = 10) -> list[dict]:
        service = self._service("drive", "v3")
        result = self._call(
            service.files().list,
            pageSize=max(1, min(int(limit or 10), 30)),
            q=query or None,
            fields="files(id,name,mimeType,modifiedTime,size)",
            orderBy="modifiedTime desc",
        )
        return [
            {
                "id": item.get("id", ""),
                "name": item.get("name", ""),
                "mime_type": item.get("mimeType", ""),
                "modified": item.get("modifiedTime", ""),
                "size": item.get("size", ""),
            }
            for item in result.get("files", []) or []
        ]

    def download_file(self, file_id: str, out_path: Path) -> dict:
        service = self._service("drive", "v3")
        meta = self._call(
            service.files().get, fileId=file_id, fields="id,name,mimeType"
        )
        mime = meta.get("mimeType", "")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if mime.startswith("application/vnd.google-apps"):
            data = self._call(
                service.files().export_media, fileId=file_id, mimeType="text/plain"
            )
            if isinstance(data, str):
                data = data.encode("utf-8")
            out_path = out_path.with_suffix(".txt")
        else:
            data = self._call(service.files().get_media, fileId=file_id)
        out_path.write_bytes(data)
        return {
            "path": str(out_path),
            "name": meta.get("name", file_id),
            "bytes": len(data),
        }
