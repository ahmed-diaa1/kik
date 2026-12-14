"""إرسال رسالة لصاحبه على تليجرام من غير ما البوت يكون شغال.

الاستخدام: الأدوات (عشان كيك يبعتله لوحده)، والـjobs، وأمر `run.py notify`.
"""
from __future__ import annotations

from typing import Callable

from .config import Settings

API = "https://api.telegram.org/bot{token}/sendMessage"
MAX_CHARS = 4000


class NotifyError(RuntimeError):
    pass


def send_telegram(
    settings: Settings,
    text: str,
    chat_id: str | None = None,
    poster: Callable[..., object] | None = None,
) -> tuple[bool, str]:
    """بيبعت رسالة. بيرجع (نجح؟، رسالة عربي مفهومة)."""
    body = (text or "").strip()
    if not body:
        return False, "الرسالة فاضية."
    if not settings.telegram_token:
        return False, "TELEGRAM_BOT_TOKEN فاضي في .env، فمش هعرف أبعت."
    target = chat_id or (settings.owner_ids[0] if settings.owner_ids else "")
    if not target:
        return False, "OWNER_TELEGRAM_ID فاضي في .env، فمش عارف أبعت لمين."

    payload = {"chat_id": str(target), "text": body[:MAX_CHARS], "disable_web_page_preview": True}
    if poster is None:
        import httpx

        poster = httpx.post
    try:
        response = poster(API.format(token=settings.telegram_token), json=payload, timeout=20.0)
    except Exception as exc:  # noqa: BLE001
        return False, f"مش قادر أوصل لتليجرام: {type(exc).__name__}: {exc}"

    status = getattr(response, "status_code", 0)
    if status == 200:
        return True, "اتبعتت."
    detail = ""
    try:
        detail = str(response.json().get("description", ""))[:200]
    except Exception:  # noqa: BLE001
        detail = str(getattr(response, "text", ""))[:200]
    if status == 403:
        return False, f"تليجرام رفض: {detail} (غالبًا صاحبه مفتحش محادثة مع البوت)."
    if status == 401:
        return False, f"التوكن غلط أو اتلغى: {detail}"
    return False, f"تليجرام رجع {status}: {detail}"
