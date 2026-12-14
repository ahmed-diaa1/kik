"""ويب شات موبايل: نفس كيك، بس في متصفح الموبايل.

مبني على مكتبة بايثون القياسية بس (http.server) — مفيش أي اعتماد جديد،
فبيشتغل على أي جهاز فيه بايثون، ومن غير أي مفاتيح.
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

PAGE = """<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#101418">
<title>كيك</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
  body { margin:0; background:#0d1117; color:#e6edf3; font:16px/1.6 system-ui,-apple-system,"Segoe UI",Tahoma,sans-serif;
         display:flex; flex-direction:column; height:100dvh; }
  header { padding:10px 14px; background:#11161d; border-bottom:1px solid #1f2630;
           display:flex; align-items:center; justify-content:space-between; position:sticky; top:0; }
  header b { font-size:18px; }
  header span { font-size:12px; color:#8b98a5; }
  #log { flex:1; overflow-y:auto; padding:12px; display:flex; flex-direction:column; gap:10px; }
  .b { max-width:85%; padding:10px 13px; border-radius:16px; white-space:pre-wrap; word-wrap:break-word; }
  .me { align-self:flex-start; background:#2563eb; border-bottom-right-radius:5px; }
  .kik { align-self:flex-end; background:#1c232c; border-bottom-left-radius:5px; }
  .meta { font-size:11px; color:#7d8896; margin-top:6px; }
  form { display:flex; gap:8px; padding:10px 12px calc(10px + env(safe-area-inset-bottom));
         background:#11161d; border-top:1px solid #1f2630; }
  input { flex:1; min-width:0; padding:12px 14px; font-size:16px; border-radius:22px;
          border:1px solid #2a3340; background:#0d1117; color:#e6edf3; }
  button { padding:12px 18px; font-size:16px; border:0; border-radius:22px; background:#2563eb; color:#fff; }
  button:disabled { opacity:.5; }
  #setup { padding:10px 12px; background:#131a22; border-top:1px solid #1f2630; font-size:13px; }
  #setup input { width:100%; margin-top:6px; }
  #setup button { width:100%; margin-top:6px; padding:10px; }
  a { color:#7ab7ff; }
</style>
</head>
<body>
<header><b>كيك</b><span id="who">جاري التحميل…</span></header>
<div id="log">
  <div class="b kik">أهلاً. اكتب اللي محتاجه: مذاكرة، تنبيه، ملف، أو سؤال.<div class="meta">كيك</div></div>
</div>
<div id="setup">
  <div id="setup-note">الموديل شغال بنسخة تجريبية من غير مفتاح. حط مفتاح Gemini هنا وهيرد بجد.</div>
  <input id="key" type="password" placeholder="مفتاح Gemini (اختياري)" autocomplete="off">
  <button id="save">حفظ المفتاح</button>
</div>
<form id="f"><input id="q" placeholder="اكتب رسالة…" autocomplete="off"><button id="send">إرسال</button></form>
<script>
const log = document.getElementById('log'), q = document.getElementById('q'), f = document.getElementById('f');
const who = document.getElementById('who'), send = document.getElementById('send');
function add(text, cls, meta) {
  const d = document.createElement('div');
  d.className = 'b ' + cls;
  d.textContent = text;
  if (meta) { const m = document.createElement('div'); m.className = 'meta'; m.textContent = meta; d.appendChild(m); }
  log.appendChild(d); log.scrollTop = log.scrollHeight; return d;
}
async function status() {
  try {
    const r = await fetch('/api/status'); const j = await r.json();
    who.textContent = j.model + (j.real ? ' • مفتاح موجود' : ' • نسخة تجريبية');
    document.getElementById('setup').style.display = j.real ? 'none' : 'block';
  } catch (e) { who.textContent = 'مش متصل'; }
}
f.addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const text = q.value.trim(); if (!text) return;
  add(text, 'me', 'إنت'); q.value = ''; send.disabled = true;
  const waiting = add('…', 'kik', 'كيك');
  try {
    const r = await fetch('/api/chat', {method:'POST', headers:{'content-type':'application/json'}, body: JSON.stringify({text})});
    const j = await r.json();
    waiting.remove();
    add(j.reply || j.error || 'مفيش رد', 'kik', 'كيك • ' + (j.model || ''));
  } catch (e) { waiting.textContent = 'مش قادر أوصل للسيرفر'; }
  send.disabled = false; q.focus();
});
document.getElementById('save').addEventListener('click', async () => {
  const key = document.getElementById('key').value.trim(); if (!key) return;
  const note = document.getElementById('setup-note'); note.textContent = 'بيتحفظ…';
  const r = await fetch('/api/key', {method:'POST', headers:{'content-type':'application/json'}, body: JSON.stringify({key})});
  const j = await r.json();
  note.textContent = j.ok ? 'اتحفظ. ابعت رسالة وهيرد بالموديل الحقيقي.' : (j.error || 'مش هينفع');
  document.getElementById('key').value = '';
  status();
});
status();
</script>
</body></html>
"""


@dataclass
class ChatState:
    history: list = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)


class WebChat:
    """المنطق نفسه بعيد عن الـHTTP عشان يتست بسهولة."""

    def __init__(self, settings, agent=None, deps=None, router=None):
        self.settings = settings
        self._agent = agent
        self._deps = deps
        self._router = router
        self.state = ChatState()

    # --- lazy build: السيرفر يقوم بسرعة، والموديل يتجهز عند أول رسالة
    def parts(self):
        if self._agent is None:
            from .agent_factory import build_agent, build_deps
            from .router import Router

            self._deps = build_deps(self.settings)
            self._agent = build_agent(self.settings)
            self._router = Router(self.settings)
        return self._agent, self._deps, self._router

    def status(self) -> dict[str, Any]:
        model = self.settings.model
        real = bool(
            os.environ.get("GEMINI_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
            or os.environ.get("ANTHROPIC_API_KEY")
            or model.startswith("ollama:")
        )
        return {"model": model, "real": real}

    def reply(self, text: str) -> dict[str, Any]:
        from .router import RouterError
        from .runner import finish_answer, run_turn

        text = (text or "").strip()
        if not text:
            return {"error": "اكتب رسالة الأول", "model": self.settings.model}
        with self.state.lock:
            try:
                agent, deps, router = self.parts()
                turn = run_turn(agent, deps, router, "web", text, history=self.state.history)
                self.state.history = list(turn.messages)[-self.settings.max_history_messages :]
                return {
                    "reply": finish_answer(turn.output, turn, self.settings),
                    "model": turn.summary(),
                }
            except RouterError as exc:
                return {"error": f"مش عارف أرد: {exc}", "model": self.settings.model}
            except Exception as exc:  # noqa: BLE001
                return {"error": f"حصل خطأ: {type(exc).__name__}: {exc}", "model": self.settings.model}

    def save_key(self, key: str) -> dict[str, Any]:
        key = (key or "").strip()
        if len(key) < 20:
            return {"ok": False, "error": "المفتاح قصير أو مش صح"}
        from .setup_cmd import env_content, write_env

        env_file = self.settings.repo_root / ".env"
        base = env_file.read_text(encoding="utf-8") if env_file.exists() else ""
        content = env_content(
            base,
            model="google:gemini-flash-latest",
            key_name="GEMINI_API_KEY",
            key_value=key,
        )
        write_env(env_file, content)
        os.environ["GEMINI_API_KEY"] = key
        os.environ["AGENT_MODEL"] = "google:gemini-flash-latest"
        self.settings = type(self.settings)(**{**self.settings.__dict__, "model": "google:gemini-flash-latest"})
        self._agent = None  # يعيد بناء الموديل بالمفتاح الجديد
        self.state.history = []
        return {"ok": True}


def make_handler(chat: WebChat):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # هادي: مفيش لوج لكل طلب
            return

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("content-type", ctype)
            self.send_header("content-length", str(len(body)))
            self.send_header("cache-control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, payload: dict, code: int = 200) -> None:
            self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def do_GET(self):  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path in {"/", "/index.html"}:
                self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/api/status":
                self._json(chat.status())
            else:
                self._json({"error": "مش موجود"}, 404)

        def do_POST(self):  # noqa: N802
            path = self.path.split("?", 1)[0]
            length = int(self.headers.get("content-length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                self._json({"error": "بيانات مش مفهومة"}, 400)
                return
            if path == "/api/chat":
                self._json(chat.reply(str(payload.get("text", ""))))
            elif path == "/api/key":
                self._json(chat.save_key(str(payload.get("key", ""))))
            else:
                self._json({"error": "مش موجود"}, 404)

    return Handler


def serve(settings, host: str = "0.0.0.0", port: int = 8000) -> ThreadingHTTPServer:
    chat = WebChat(settings)
    httpd = ThreadingHTTPServer((host, port), make_handler(chat))
    return httpd
