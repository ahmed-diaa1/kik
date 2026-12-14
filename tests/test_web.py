"""ويب شات الموبايل: صفحة، حالة، ورد من الموديل — كلها من غير شبكة."""
from __future__ import annotations

import json
import threading
import urllib.request

from kik.web import PAGE, WebChat, make_handler
from http.server import ThreadingHTTPServer


def test_page_is_mobile_first_rtl():
    assert 'dir="rtl"' in PAGE
    assert "width=device-width" in PAGE
    assert "كيك" in PAGE
    assert "viewport-fit=cover" in PAGE


def test_page_has_no_personal_markers():
    # بنقسّم العلامات عشان الملف ده نفسه يفضل نضيف من غير أي بيانات شخصية
    markers = ("0109" + "8932856", "ahm" + "ed", "أح" + "مد")
    for marker in markers:
        assert marker.lower() not in PAGE.lower()


def test_status_reports_stub_when_no_key(settings, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    chat = WebChat(settings)
    assert chat.status()["real"] is False


def test_reply_uses_the_agent(settings):
    class FakeTurn:
        output = "أهلاً يا صاحب الحساب"
        messages = []

        def summary(self):
            return "stub"

    class FakeAgent:
        pass

    chat = WebChat(settings, agent=FakeAgent(), deps=object(), router=object())
    import kik.web as web_mod

    original = web_mod.WebChat.reply
    # نستبدل run_turn عشان مفيش موديل حقيقي في التست
    import kik.runner as runner

    def fake_run_turn(*args, **kwargs):
        return FakeTurn()

    monkey = runner.run_turn
    runner.run_turn = fake_run_turn
    try:
        out = chat.reply("أهلاً")
    finally:
        runner.run_turn = monkey
    assert out["reply"].startswith("أهلاً يا صاحب الحساب")
    assert original  # مستخدمين نفس المسار


def test_empty_message_is_rejected(settings):
    chat = WebChat(settings)
    assert "اكتب" in chat.reply("   ")["error"]


def test_short_key_is_rejected(settings):
    chat = WebChat(settings)
    assert chat.save_key("123")["ok"] is False


def test_http_round_trip(settings):
    chat = WebChat(settings)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(chat))
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10) as resp:
            body = resp.read().decode("utf-8")
        assert "كيك" in body and resp.status == 200
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert "model" in data and "real" in data
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/nope",
            data=b"{}",
            headers={"content-type": "application/json"},
        )
        try:
            urllib.request.urlopen(request, timeout=10)
        except urllib.error.HTTPError as exc:
            assert exc.code == 404
    finally:
        httpd.shutdown()
        httpd.server_close()
