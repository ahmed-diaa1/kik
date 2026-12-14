from __future__ import annotations

import pytest

from kik.tools import web as web_tools


def _fake_dns(monkeypatch, address: str = "93.184.216.34"):
    monkeypatch.setattr(
        web_tools.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", (address, 0))]
    )


def test_guard_blocks_localhost():
    with pytest.raises(web_tools.WebBlocked):
        web_tools.guard_url("http://localhost:8000/x")


def test_guard_blocks_private_ip(monkeypatch):
    _fake_dns(monkeypatch, "192.168.1.10")
    with pytest.raises(web_tools.WebBlocked):
        web_tools.guard_url("http://internal.example.com/")


def test_guard_blocks_loopback_ip(monkeypatch):
    _fake_dns(monkeypatch, "127.0.0.1")
    with pytest.raises(web_tools.WebBlocked):
        web_tools.guard_url("http://example.com/")


def test_guard_blocks_scheme():
    for url in ("file:///etc/passwd", "ftp://example.com/x", "javascript:alert(1)"):
        with pytest.raises(web_tools.WebBlocked):
            web_tools.guard_url(url)


def test_guard_allows_public(monkeypatch):
    _fake_dns(monkeypatch)
    assert web_tools.guard_url("https://example.com/page").startswith("https://example.com")


def test_html_to_text_strips_tags():
    text = web_tools.html_to_text("<html><script>x=1</script><p>أهلاً</p><b>بك</b></html>")
    assert "أهلاً" in text and "بك" in text and "script" not in text


def test_fetch_url_uses_http(monkeypatch, call_tool):
    class FakeResponse:
        status_code = 200
        headers = {"content-type": "text/html; charset=utf-8"}
        text = "<html><body><h1>عنوان</h1><p>محتوى</p></body></html>"
        url = "https://example.com/"

    _fake_dns(monkeypatch)
    monkeypatch.setattr(web_tools, "_http_get", lambda url, params=None: FakeResponse())
    result = call_tool("fetch_url", allow_web=True, url="https://example.com/")
    assert "عنوان" in result and "200" in result


def test_web_disabled(call_tool):
    assert "مقفول" in call_tool("fetch_url", url="https://example.com/")


def test_search_parses_results(monkeypatch, call_tool):
    class FakeResponse:
        status_code = 200
        text = (
            '<a class="result__a" href="https://a.example/1">نتيجة أولى</a>'
            '<a class="result__a" href="https://a.example/2">نتيجة تانية</a>'
        )

    monkeypatch.setattr(web_tools, "_http_get", lambda url, params=None: FakeResponse())
    result = call_tool("web_search", allow_web=True, query="test", limit=2)
    assert "نتيجة أولى" in result and "a.example/2" in result
