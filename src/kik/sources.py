"""قراءة المصادر: كيك بياخد لينكات أو ملفات، يقراها، ويطلع منها معرفة تتحفظ عنده.

الفكرة: صاحبه بيبعتله لينكات كتير (مقالات، توثيق، ريبوهات) وملفات. بدل ما
كيك يخزن قايمة لينكات، كل مصدر بيتقرا، المحتوى بيتلخص، والتلخيص بيتحفظ
كملاحظة أو مهارة **مستنية موافقة** في نفس صندوق `learn`.

القواعد (كود، مش كلام في البرومبت):
- كل مصدر بيتقرا لوحده: مصدر فاشل مابيوقفش اللي بعده. التقرير بيقول كل
  واحد فشل ليه، بكلام صاحبه.
- الفيديو مش بيتقرا. بيترجع مرفوض صريح، مش محاولة ولا تخمين.
- الملاحظة الجديدة بتتكتب في `_pending`، ومابتشتغلش غير بـ`learn approve`.
- مفيش استبدال صامت لمهارة موجودة (نفس قاعدة `learn`).
"""
from __future__ import annotations

import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from html import unescape
from urllib.parse import urlparse

from .config import Settings
from .learn import MAX_BODY, pending_dir, skills_dir, slugify, write_learned
from .offline import is_online

MAX_ITEMS = 50
MAX_TEXT = 40_000
TIMEOUT = 25.0
MIN_NOTE = 80

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".flv", ".wmv", ".mpg", ".mpeg"}
VIDEO_HOSTS = (
    "youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "vimeo.com",
    "dailymotion.com",
    "tiktok.com",
    "twitch.tv",
)
TEXT_EXT = {
    ".txt",
    ".md",
    ".markdown",
    ".rst",
    ".csv",
    ".json",
    ".py",
    ".js",
    ".ts",
    ".html",
    ".htm",
    ".yml",
    ".yaml",
    ".log",
    ".ini",
    ".toml",
}
DOC_EXT = {".pdf", ".docx", ".pptx", ".xlsx"}

WRITER_INSTRUCTIONS = (
    "انت بتقرا مصدر عشان تحتفظ باللي فيه وتفتكره بعدين. اكتب ملاحظات عملية "
    "بصيغة ماركداون: أهم ٥ لـ٨ أفكار، كل واحدة سطرين بالكتير، والأرقام وأسماء "
    "الأدوات والخطوات لو موجودة. اللي المصدر ماقلوش صراحة ماتكتبهوش. لو "
    "المصدر فيه خطوات متسلسلة اكتبها مرقّمة. عربي مصري، والمصطلح التقني "
    "بالإنجليزي. من غير مقدمات ولا كلام إنك بتقرا."
)

AR_DIGITS = str.maketrans({ord("0") + step: ord("٠") + step for step in range(10)})


class SourceError(ValueError):
    """مصدر مش عارف يتقرا — الرسالة بتتقال لصاحبه زي ما هي."""


def _num(value: int) -> str:
    return str(value).translate(AR_DIGITS)


# ---------------- التصنيف ----------------
def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def normalize(ref: str) -> str:
    """اللينك من غير سلاش في الآخر، عشان نفس الصفحة ماتتحسبش مرتين."""
    text = (ref or "").strip()
    return text.rstrip("/") if text.startswith(("http://", "https://")) else text


def classify(ref: str) -> str:
    """يرجع url أو video أو file، أو يرمي SourceError لو الحاجة مش مفهومة."""
    text = (ref or "").strip()
    if not text:
        raise SourceError("سطر فاضي")
    if text.startswith(("http://", "https://")):
        host = _host(text)
        if host.endswith("drive.google.com") and "/folders/" in text:
            return "folder"
        if any(host == name or host.endswith("." + name) for name in VIDEO_HOSTS):
            return "video"
        if Path(urlparse(text).path).suffix.lower() in VIDEO_EXT:
            return "video"
        return "url"
    path = Path(text).expanduser()
    if path.suffix.lower() in VIDEO_EXT:
        return "video"
    if not path.exists():
        raise SourceError("مش لينك http، ومفيش ملف بالمسار ده")
    return "file"


def refs_from_text(text: str) -> list[str]:
    """بياخد نص فيه لينكات أو مسارات (سطر لكل واحد) ويرجعهم بالترتيب."""
    out: list[str] = []
    for raw in (text or "").splitlines():
        line = raw.strip().strip("،,؛;").strip()
        if not line or line.startswith("#"):
            continue
        match = re.search(r"https?://\S+", line)
        out.append((match.group(0) if match else line).rstrip(".,;)"))
    return out


# ---------------- القراءة ----------------
def _get(url: str):
    """نقطة واحدة للشبكة عشان الاختبارات تقدر تعملها monkeypatch."""
    from .tools.web import _http_get

    return _http_get(url)


MAIN_RE = re.compile(r"(?is)<main\b[^>]*>(.*?)</main>")
ARTICLE_RE = re.compile(r"(?is)<article\b[^>]*>(.*?)</article>")


def _main_slice(html: str) -> str:
    """المحتوى الأساسي بس: <main> أو <article> قبل الصفحة كلها (قوائم الموقع بتلخبط الملاحظة)."""
    for pattern in (MAIN_RE, ARTICLE_RE):
        match = pattern.search(html or "")
        if match and len(match.group(1)) > 200:
            return match.group(1)
    return html or ""


def _looks_like_menu(sentence: str) -> bool:
    words = [word for word in sentence.split() if word[:1].isalpha()]
    if len(words) < 4:
        return False
    capitals = sum(1 for word in words if word[:1].isupper())
    return capitals / len(words) > 0.6


def _html_title(html: str) -> str:
    match = re.search(r"(?is)<title[^>]*>(.*?)</title>", html or "")
    return re.sub(r"\s+", " ", unescape(match.group(1))).strip() if match else ""


def _read_url(settings: Settings, url: str) -> tuple[str, str, str]:
    """يرجع (النص، اللينك النهائي، عنوان الصفحة). بيرمي SourceError بسبب مفهوم."""
    from .tools.web import WebBlocked, guard_url, html_to_text

    if not settings.allow_web:
        raise SourceError("الإنترنت مقفول في الإعدادات (ALLOW_WEB=false)")
    net = is_online(settings)
    if not net.online:
        raise SourceError(f"مفيش نت دلوقتي ({net.reason})")
    try:
        safe = guard_url(url)
    except WebBlocked as exc:
        raise SourceError(str(exc)) from None

    try:
        response = _get(safe)
    except Exception as exc:  # noqa: BLE001 - أي فشل شبكة بيترجع سبب لصاحبه
        raise SourceError(f"فشل الجلب: {type(exc).__name__}: {exc}") from None

    status = getattr(response, "status_code", 200)
    if status >= 400:
        raise SourceError(f"الموقع رد {status}")

    content_type = (response.headers.get("content-type", "") or "").lower()
    raw = response.text if hasattr(response, "text") else ""
    if not raw:
        raise SourceError("الصفحة رجعت فاضية")

    if "application/pdf" in content_type or safe.lower().endswith(".pdf"):
        return _read_pdf_bytes(response), safe, ""
    if "html" in content_type or "<html" in raw[:500].lower():
        text = html_to_text(_main_slice(raw))
        if len(text) < 400 and "<script" in raw.lower():
            raise SourceError("الصفحة بتتعرض بجافاسكريبت، والنص مش في الـHTML — مش هقدر أقراها")
        return text[:MAX_TEXT], safe, _html_title(raw)
    if content_type.startswith("text/") or "json" in content_type or "xml" in content_type:
        return raw[:MAX_TEXT], safe, ""
    raise SourceError(f"نوع المحتوى مش نص ({content_type or 'مش معروف'})")


def _read_pdf_bytes(response) -> str:
    """PDF من النت: بيتحول نص لو مكتبة القراءة موجودة."""
    from .doc_index import read_blocks

    content = getattr(response, "content", b"")
    if not content:
        raise SourceError("ملف PDF فاضي")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "source.pdf"
        path.write_bytes(content)
        try:
            blocks = read_blocks(path)
        except Exception as exc:  # noqa: BLE001
            raise SourceError(f"مش عارف أقرا الـPDF: {exc}") from None
    return "\n".join(block.text for block in blocks if block.text).strip()[:MAX_TEXT]


def _read_file(settings: Settings, ref: str) -> tuple[str, str, str]:
    path = Path(ref).expanduser()
    from .doc_index import read_blocks

    if path.suffix.lower() in DOC_EXT:
        try:
            blocks = read_blocks(path)
        except Exception as exc:  # noqa: BLE001
            raise SourceError(f"مش عارف أقرا الملف: {exc}") from None
        text = "\n".join(block.text for block in blocks if block.text).strip()
    elif path.suffix.lower() in TEXT_EXT or path.suffix == "":
        try:
            text = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError as exc:
            raise SourceError(f"مش عارف أفتح الملف: {exc}") from None
    else:
        raise SourceError(f"نوع الملف {path.suffix} مش مدعوم")
    if not text:
        raise SourceError("الملف فاضي")
    return text[:MAX_TEXT], str(path), path.stem


# ---------------- التلخيص ----------------
BOILERPLATE = (
    "join us",
    "trademark",
    "creative commons",
    "cookie",
    "subscribe",
    "newsletter",
    "privacy policy",
    "all rights reserved",
    "sign up",
    "©",
    "follow us",
    "share this",
    "read more",
    "terms of service",
    "sponsored by",
)

JUNK_TITLES = {
    "skip to content",
    "skip to main content",
    "menu",
    "navigation menu",
    "search",
    "home",
    "content",
    "navigation",
    "toggle navigation",
}


def _title_for(ref: str, text: str, hint: str = "") -> str:
    for candidate in (hint, *(text or "").splitlines()):
        clean = (candidate or "").strip().lstrip("#").strip()
        if clean.lower() in JUNK_TITLES:
            continue
        if 8 <= len(clean) <= 120:
            return clean
    path = urlparse(ref).path.strip("/")
    return (path.split("/")[-1] or _host(ref) or "مصدر").replace("-", " ")[:80]


def looks_procedural(text: str) -> bool:
    """خطوات مرقّمة كفاية إنها تبقى مهارة، مش مجرد ملاحظة."""
    numbered = re.findall(r"(?m)^\s*\d+[.)]\s+\S", text or "")
    return len(numbered) >= 3


def local_note(title: str, ref: str, text: str) -> str:
    """ملاحظة مبدئية من غير موديل: أهم الجمل من النص نفسه، من غير تكرار."""
    clean = re.sub(r"[ \t]+", " ", text or "")
    picked: list[str] = []
    seen: set[str] = set()
    lowered_title = (title or "").lower()[:60]
    for chunk in re.split(r"(?<=[.!?؟])\s+|\n+", clean):
        sentence = chunk.strip(" -–—•*\t")
        if len(sentence) < 45 or len(sentence.split()) < 8:
            continue
        if any(word in sentence.lower() for word in BOILERPLATE):
            continue
        if _looks_like_menu(sentence):
            continue
        key = sentence[:60].lower()
        if key in seen or (lowered_title and key == lowered_title):
            continue
        seen.add(key)
        picked.append(sentence[:400])
        if len(picked) >= 8:
            break
    if not picked:
        picked = [clean.strip()[:600] or "(المصدر مفيش فيه نص مفيد)"]
    lines = ["## أهم اللي فيه"] + [f"- {sentence}" for sentence in picked]
    lines += ["", "> ملاحظة مبدئية اتكتبت من غير موديل. راجعها قبل ما تعتمدها."]
    return "\n".join(lines)


def distil_note(
    settings: Settings,
    title: str,
    ref: str,
    text: str,
    *,
    deps=None,
    build_agent=None,
) -> tuple[str, str]:
    """يرجع (نص الملاحظة، الطريقة: model أو local)."""
    prompt = (
        f"المصدر: {ref}\nالعنوان: {title}\n\n"
        "النص اللي اتقرا:\n"
        f"{text[:MAX_TEXT]}\n\n"
        "اكتب الملاحظات دلوقتي."
    )
    try:
        if build_agent is not None:
            agent = build_agent()
        else:
            from pydantic_ai import Agent

            from .agent_factory import default_model

            agent = Agent(
                default_model(settings),
                deps_type=type(deps),
                instructions=WRITER_INSTRUCTIONS,
                retries=1,
                name="source-reader",
            )
        run = getattr(agent, "run_sync", None)
        output = str(run(prompt, deps=deps).output) if run is not None else str(agent(prompt))
        body = output.strip()
        if len(body) >= MIN_NOTE:
            return body, "model"
    except Exception:  # noqa: BLE001 - الفشل هنا مش سبب لضياع المصدر
        pass
    return local_note(title, ref, text), "local"


# ---------------- التشغيل ----------------
@dataclass
class SourceResult:
    ref: str
    kind: str
    status: str  # kept | failed | skipped
    title: str = ""
    reason: str = ""
    note: str = ""
    chars: int = 0
    how: str = ""

    @property
    def kept(self) -> bool:
        return self.status == "kept"


@dataclass
class IngestReport:
    results: list[SourceResult] = field(default_factory=list)

    @property
    def kept(self) -> list[SourceResult]:
        return [row for row in self.results if row.status == "kept"]

    @property
    def failed(self) -> list[SourceResult]:
        return [row for row in self.results if row.status != "kept"]

    def message(self) -> str:
        if not self.results:
            return "مفيش مصادر في الطلب."
        kept = self.kept
        failed = [row for row in self.results if row.status == "failed"]
        skipped = [row for row in self.results if row.status == "skipped"]
        head = f"قرأت {_num(len(kept))} من {_num(len(self.results))} مصدر."
        tail = []
        if failed:
            tail.append(f"{_num(len(failed))} مش عرفت أقراهم")
        if skipped:
            tail.append(f"{_num(len(skipped))} اتخطوا")
        if tail:
            head += " " + "، و".join(tail) + "."
        lines = [head]
        if kept:
            lines.append("")
            lines.append("اتحفظوا ملاحظات مستنية موافقتك (learn list تشوفهم، وlearn approve <الاسم> يفعّلهم):")
            for row in kept:
                what = "مهارة" if (row.note or "").startswith("skill:") else "ملاحظة"
                name = (row.note or "").split(":", 1)[-1]
                how = " — من غير موديل، راجعها" if row.how == "local" else ""
                lines.append(f"- {row.title or row.ref} ← {what} «{name}» ({_num(row.chars)} حرف){how}")
        if failed:
            lines.append("")
            lines.append("مش عرفت أقرا:")
            for row in failed:
                lines.append(f"- {row.ref} — {row.reason}")
        if skipped:
            lines.append("")
            lines.append("اتخطى:")
            for row in skipped:
                lines.append(f"- {row.ref} — {row.reason}")
        return "\n".join(lines)


def known_origins(settings: Settings) -> set[str]:
    """المصادر اللي اتقرت قبل كده وملاحظتها لسه موجودة (مستنية أو مفعّلة)."""
    origins: set[str] = set()
    for folder in (pending_dir(settings), skills_dir(settings)):
        if not folder.exists():
            continue
        for path in folder.glob("*.md"):
            match = re.search(r"(?m)^origin:\s*(\S+)\s*$", path.read_text(encoding="utf-8", errors="replace"))
            if match:
                origins.add(normalize(match.group(1)))
    return origins


def _prepare(settings: Settings, refs: list[str]) -> list[SourceResult]:
    """تصفية أولية: تكرار، حد العدد، وفيديو — قبل أي نت."""
    results: list[SourceResult] = []
    seen: set[str] = set()
    already = known_origins(settings)
    queued = 0
    for ref in refs:
        clean = (ref or "").strip()
        if not clean:
            continue
        if normalize(clean) in seen:
            results.append(SourceResult(clean, "url", "skipped", reason="مكرر في نفس الطلب"))
            continue
        seen.add(normalize(clean))
        if normalize(clean) in already:
            results.append(
                SourceResult(clean, "url", "skipped", reason="نفس المصدر اتقرا قبل كده — ملاحظته موجودة في learn list")
            )
            continue
        if queued >= MAX_ITEMS:
            results.append(
                SourceResult(clean, "url", "skipped", reason=f"أكتر من {_num(MAX_ITEMS)} مصدر في مرة واحدة")
            )
            continue
        queued += 1
        try:
            kind = classify(clean)
        except SourceError as exc:
            results.append(SourceResult(clean, "unknown", "failed", reason=str(exc)))
            continue
        if kind == "folder":
            results.append(
                SourceResult(
                    clean,
                    "folder",
                    "skipped",
                    reason="فولدر درايف: كيك بيقرا ملفات، مش فولدرات — ابعت اللينك المباشر للملف",
                )
            )
            continue
        if kind == "video":
            results.append(
                SourceResult(
                    clean,
                    "video",
                    "skipped",
                    reason="فيديو: كيك مابيشوفش فيديو، فده مش هيتقرا هنا",
                )
            )
            continue
        results.append(SourceResult(clean, kind, "pending"))
    return results


def ingest(
    settings: Settings,
    refs: list[str],
    *,
    deps=None,
    build_agent=None,
) -> IngestReport:
    """بيقرا كل مصدر لوحده ويكتب الملاحظات في _pending. مابيوقفش على فشل."""
    report = IngestReport(_prepare(settings, refs))
    for row in report.results:
        if row.status != "pending":
            continue
        try:
            if row.kind == "url":
                text, final, hint = _read_url(settings, row.ref)
            else:
                text, final, hint = _read_file(settings, row.ref)
            if len(text.strip()) < MIN_NOTE:
                raise SourceError("المحتوى قصير أوي، مفيش فيه حاجة تتحفظ")
            title = _title_for(final or row.ref, text, hint)
            body, how = distil_note(settings, title, final or row.ref, text, deps=deps, build_agent=build_agent)
            kind = "skill" if looks_procedural(body) else "source-note"
            note = f"# {title}\n\nالمصدر: {final or row.ref}\nاتقرا: {datetime.now().strftime('%Y-%m-%d')}\n\n{body}"
            learned = write_learned(
                settings,
                title,
                note,
                source="source",
                kind=kind,
                origin=normalize(final or row.ref),
            )
            row.status = "kept"
            row.title = title
            row.chars = len(text)
            row.how = how
            row.note = f"{kind}:{learned.name}"
        except SourceError as exc:
            row.status = "failed"
            row.reason = str(exc)
        except ValueError as exc:
            row.status = "failed"
            row.reason = str(exc)
        except Exception as exc:  # noqa: BLE001 - مصدر واحد مايوقعش الباقي
            row.status = "failed"
            row.reason = f"{type(exc).__name__}: {exc}"
    return report


def list_pending_notes(settings: Settings) -> list[Path]:
    """الملاحظات المستنية (اللي جاية من مصادر) جنب مهارات learn."""
    folder = pending_dir(settings)
    if not folder.exists():
        return []
    out = []
    for path in sorted(folder.glob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        if "kind: source-note" in text or "source: source" in text:
            out.append(path)
    return out
