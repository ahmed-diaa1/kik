"""أدوات الويب: جلب صفحة + بحث. فيها حماية من إن الوكيل يقرا شبكة داخلية."""
from __future__ import annotations

import ipaddress
import re
import socket
from html import unescape
from typing import Any
from urllib.parse import urlparse

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..offline import is_online

MAX_BYTES = 2_000_000
MAX_CHARS = 8000
TIMEOUT = 20.0
USER_AGENT = "Mozilla/5.0 (compatible; ADAgent/1.0)"


class WebBlocked(ValueError):
    pass


def _http_get(url: str, params: dict[str, Any] | None = None) -> Any:
    """نقطة واحدة للشبكة، عشان الاختبارات تقدر تعملها monkeypatch."""
    import httpx

    return httpx.get(
        url,
        params=params,
        timeout=TIMEOUT,
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},
    )


def guard_url(url: str) -> str:
    """يرفض أي عنوان مش http/https أو بيشاور على الشبكة الداخلية (SSRF)."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in {"http", "https"}:
        raise WebBlocked("لازم يبدأ بـ http:// أو https://")
    host = parsed.hostname
    if not host:
        raise WebBlocked("اللينك مفيهوش اسم موقع.")
    if host in {"localhost", "localhost.localdomain"}:
        raise WebBlocked("العناوين الداخلية ممنوعة.")

    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        raise WebBlocked(f"مش قادر ألاقي الموقع: {host}") from None

    for info in infos:
        address = info[4][0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            continue
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise WebBlocked("العنوان ده بيروح على شبكة داخلية، ممنوع.")
    return parsed.geturl()


def html_to_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", html)
    html = re.sub(r"(?is)<br\s*/?>", "\n", html)
    html = re.sub(r"(?is)</(p|div|li|h[1-6]|tr)>", "\n", html)
    text = re.sub(r"(?s)<[^>]+>", " ", html)
    text = unescape(text)
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def _extract_results(html: str, limit: int) -> list[str]:
    """بيدوّر على نتايج DuckDuckGo في الـ HTML من غير أي مكتبة زيادة."""
    pattern = re.compile(
        r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>',
        re.S,
    )
    out: list[str] = []
    for match in pattern.finditer(html):
        title = html_to_text(match.group("title"))
        href = unescape(match.group("href"))
        if title and href:
            out.append(f"- {title}\n  {href}")
        if len(out) >= limit:
            break
    return out


def register_web_tools(agent) -> None:
    @agent.tool
    def fetch_url(ctx: RunContext[AgentDeps], url: str, max_chars: int = 5000) -> str:
        """يجيب صفحة ويب ويحوّلها نص. بيرجع النص + اللينك النهائي."""
        if not ctx.deps.settings.allow_web:
            return "الإنترنت مقفول في الإعدادات (ALLOW_WEB=false)."
        net = is_online(ctx.deps.settings)
        if not net.online:
            return f"مفيش نت دلوقتي ({net.reason}). جرب تاني لما الاتصال يرجع."
        try:
            safe_url = guard_url(url)
        except WebBlocked as exc:
            return f"مرفوض: {exc}"

        try:
            response = _http_get(safe_url)
        except Exception as exc:  # noqa: BLE001 - أي فشل شبكة بيترجع نص للوكيل
            return f"فشل الجلب: {type(exc).__name__}: {exc}"

        content_type = response.headers.get("content-type", "")
        raw = response.text if hasattr(response, "text") else ""
        if len(raw.encode("utf-8", errors="ignore")) > MAX_BYTES:
            raw = raw[:MAX_BYTES]

        is_html = "html" in content_type.lower() or "<html" in raw[:500].lower()
        text = html_to_text(raw) if is_html else raw
        limit = max(200, min(int(max_chars or 5000), MAX_CHARS))
        clipped = text[:limit]
        note = "" if len(text) <= limit else f"\n\n...(باقي الصفحة {len(text) - limit} حرف)"
        final_url = getattr(response, "url", safe_url)
        return f"[{response.status_code}] {final_url}\n\n{clipped}{note}"

    @agent.tool
    def web_search(ctx: RunContext[AgentDeps], query: str, limit: int = 5) -> str:
        """بحث سريع على الويب (DuckDuckGo) وبيرجع عناوين ولينكات."""
        if not ctx.deps.settings.allow_web:
            return "الإنترنت مقفول في الإعدادات (ALLOW_WEB=false)."
        net = is_online(ctx.deps.settings)
        if not net.online:
            return f"مفيش نت دلوقتي ({net.reason}). البحث محتاج اتصال."
        query = (query or "").strip()
        if not query:
            return "اكتب كلمة البحث."
        count = max(1, min(int(limit or 5), 10))
        try:
            response = _http_get("https://html.duckduckgo.com/html/", params={"q": query})
        except Exception as exc:  # noqa: BLE001
            return f"البحث فشل: {type(exc).__name__}: {exc}"

        if getattr(response, "status_code", 0) != 200:
            return f"البحث رجع {response.status_code}. جرب تاني أو استخدم fetch_url على لينك معروف."

        results = _extract_results(response.text, count)
        if not results:
            return "مفيش نتايج واضحة. جرب صياغة تانية."
        return "\n".join(results)
