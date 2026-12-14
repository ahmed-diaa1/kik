"""قراءة المصادر: كل مصدر لوحده، الفشل بيتقال سببه، والفيديو مرفوض صريح."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from kik import sources
from kik.learn import approve, body_of, kind_of, list_pending, pending_dir, skills_dir
from kik.tools.web import guard_url as real_guard_url

HTML = """
<html><head><title>OWASP Top 10 for LLM Applications</title></head>
<body>
<h1>OWASP Top 10 for LLM Applications 2025</h1>
<p>Prompt injection is the first risk in the list. It happens when untrusted text
reaches the model and changes what the app does.</p>
<p>Sensitive information disclosure comes second, and it covers leaking secrets
through answers or through tool calls the agent makes on the user's behalf.</p>
<p>Excessive agency is another risk: the agent has tools it does not need, and
it can act without the owner approving the action first.</p>
</body></html>
"""

NOTE_BODY = (
    "## أهم اللي فيه\n"
    "- prompt injection أول خطر في القايمة، وسببه نص خارجي بيغيّر سلوك التطبيق.\n"
    "- تسريب المعلومات الحساسة تاني خطر، وبيحصل من الأجوبة أو من الأدوات.\n"
    "- السلطة الزيادة: الوكيل عنده أدوات مش محتاجها وبيتصرف من غير موافقة.\n"
)

STEPS_BODY = (
    "## خطوات\n"
    "1. نزّل الأداة من الريبو الرسمي.\n"
    "2. شغّل الفحص على الهدف المكتوب في التصريح.\n"
    "3. راجع النتيجة قبل ما تكتبها في التقرير.\n"
    "4. امسح أي بيانات حقيقية من المخرجات.\n"
)


class FakeResponse:
    def __init__(self, text: str, status: int = 200, content_type: str = "text/html; charset=utf-8"):
        self.text = text
        self.status_code = status
        self.headers = {"content-type": content_type}
        self.content = text.encode("utf-8")


class FakeRun:
    def __init__(self, output: str):
        self.output = output


class FakeAgent:
    def __init__(self, output: str):
        self.output = output

    def run_sync(self, prompt: str, deps=None):
        return FakeRun(self.output)


@pytest.fixture(autouse=True)
def _no_dns(monkeypatch):
    """أسماء الاختبار مش حقيقية، فبنعدّي فحص العنوان في الاختبارات دي بس."""
    monkeypatch.setattr("kik.tools.web.guard_url", lambda url: url)


def web_settings(settings):
    return replace(settings, allow_web=True)


def fake_get(mapping, calls=None):
    def _get(url: str):
        if calls is not None:
            calls.append(url)
        if url in mapping:
            value = mapping[url]
            if isinstance(value, Exception):
                raise value
            return value
        raise AssertionError(f"طلب شبكة مش متوقع: {url}")

    return _get


# ---------------- التصنيف ----------------
def test_classify_url_video_and_file(tmp_path):
    assert sources.classify("https://owasp.org/projects/agentic-ai-goat") == "url"
    assert sources.classify("https://www.youtube.com/watch?v=abc") == "video"
    assert sources.classify("https://example.org/course/lesson1.mp4") == "video"
    assert sources.classify("Section 3 - onion services.mp4") == "video"
    local = tmp_path / "notes.md"
    local.write_text("# سطر\n", encoding="utf-8")
    assert sources.classify(str(local)) == "file"


def test_internal_address_is_refused_as_a_source(settings, monkeypatch):
    monkeypatch.setattr("kik.tools.web.guard_url", real_guard_url)
    report = sources.ingest(
        web_settings(settings),
        ["http://localhost:8080/secret"],
        build_agent=lambda: FakeAgent(NOTE_BODY),
    )
    assert report.results[0].status == "failed"
    assert "داخلية" in report.results[0].reason


def test_drive_folder_is_refused_not_guessed(settings):
    report = sources.ingest(
        settings,
        ["https://drive.google.com/drive/folders/109KL6UxnbLY3WwnHj32ZjvVsDCVoa7J1"],
        build_agent=lambda: FakeAgent(NOTE_BODY),
    )
    assert report.results[0].status == "skipped"
    assert "فولدر" in report.results[0].reason


def test_classify_rejects_junk():
    with pytest.raises(sources.SourceError):
        sources.classify("حاجة مش لينك ولا ملف")


def test_refs_from_text_reads_one_per_line():
    text = "https://a.example/x\n\n# تعليق\nhttps://b.example/y،\n"
    assert sources.refs_from_text(text) == ["https://a.example/x", "https://b.example/y"]


# ---------------- التشغيل ----------------
def test_video_is_refused_plainly_and_never_fetched(settings):
    calls: list[str] = []
    report = sources.ingest(
        web_settings(settings),
        ["https://www.youtube.com/watch?v=abc"],
        build_agent=lambda: FakeAgent(NOTE_BODY),
    )
    assert calls == []
    assert report.kept == []
    assert "فيديو" in report.results[0].reason
    assert "كيك مابيشوفش فيديو" in report.message()


def test_one_bad_source_does_not_stop_the_rest(settings, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(
        sources,
        "_get",
        fake_get(
            {
                "https://broken.example/": FakeResponse("forbidden", status=403),
                "https://good.example/": FakeResponse(HTML),
            },
            calls,
        ),
    )
    report = sources.ingest(
        web_settings(settings),
        ["https://broken.example/", "https://good.example/"],
        build_agent=lambda: FakeAgent(NOTE_BODY),
    )
    assert len(report.results) == 2
    assert report.results[0].status == "failed"
    assert "403" in report.results[0].reason
    assert report.results[1].status == "kept"
    assert calls == ["https://broken.example/", "https://good.example/"]


def test_network_error_is_reported_not_raised(settings, monkeypatch):
    monkeypatch.setattr(sources, "_get", fake_get({"https://down.example/": OSError("boom")}))
    report = sources.ingest(
        web_settings(settings),
        ["https://down.example/"],
        build_agent=lambda: FakeAgent(NOTE_BODY),
    )
    assert report.results[0].status == "failed"
    assert "فشل الجلب" in report.results[0].reason


def test_web_off_in_settings_is_a_reason(settings):
    report = sources.ingest(settings, ["https://good.example/"], build_agent=lambda: FakeAgent(NOTE_BODY))
    assert report.results[0].status == "failed"
    assert "ALLOW_WEB" in report.results[0].reason


def test_note_lands_in_pending_and_is_not_active(settings, monkeypatch):
    monkeypatch.setattr(sources, "_get", fake_get({"https://good.example/": FakeResponse(HTML)}))
    report = sources.ingest(
        web_settings(settings),
        ["https://good.example/"],
        build_agent=lambda: FakeAgent(NOTE_BODY),
    )
    assert report.kept and report.kept[0].how == "model"
    path = pending_dir(settings) / f"{report.kept[0].note.split(':', 1)[1]}.md"
    assert path.exists()
    text = path.read_text(encoding="utf-8")
    assert "kind: source-note" in text
    assert "origin: https://good.example" in text
    assert "المصدر: https://good.example/" in text
    assert not list(skills_dir(settings).glob("*.md"))


def test_procedural_source_becomes_a_skill_candidate(settings, monkeypatch):
    monkeypatch.setattr(sources, "_get", fake_get({"https://howto.example/": FakeResponse(HTML)}))
    report = sources.ingest(
        web_settings(settings),
        ["https://howto.example/"],
        build_agent=lambda: FakeAgent(STEPS_BODY),
    )
    name = report.kept[0].note.split(":", 1)[1]
    assert kind_of(pending_dir(settings) / f"{name}.md") == "skill"


def test_local_fallback_when_no_model(settings, monkeypatch):
    monkeypatch.setattr(sources, "_get", fake_get({"https://good.example/": FakeResponse(HTML)}))
    report = sources.ingest(
        web_settings(settings),
        ["https://good.example/"],
        build_agent=lambda: (_ for _ in ()).throw(RuntimeError("مفيش مفتاح")),
    )
    assert report.kept and report.kept[0].how == "local"
    assert "من غير موديل" in report.message()


def test_duplicate_links_are_read_once(settings, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(sources, "_get", fake_get({"https://good.example/": FakeResponse(HTML)}, calls))
    report = sources.ingest(
        web_settings(settings),
        ["https://good.example/", "https://good.example/"],
        build_agent=lambda: FakeAgent(NOTE_BODY),
    )
    assert calls == ["https://good.example/"]
    assert [row.status for row in report.results] == ["kept", "skipped"]


def test_local_text_file_is_read(settings, tmp_path):
    path = tmp_path / "linkedin-resources.txt"
    path.write_text(
        "# مصادر\n" + "سطر فيه كلام كفاية عشان يتقرا ويتحفظ في الملاحظة. " * 4,
        encoding="utf-8",
    )
    report = sources.ingest(settings, [str(path)], build_agent=lambda: FakeAgent(NOTE_BODY))
    assert report.kept and report.kept[0].chars > 0


def test_empty_source_is_not_kept(settings, monkeypatch):
    monkeypatch.setattr(
        sources,
        "_get",
        fake_get({"https://empty.example/": FakeResponse("<html><body></body></html>")}),
    )
    report = sources.ingest(
        web_settings(settings),
        ["https://empty.example/"],
        build_agent=lambda: FakeAgent(NOTE_BODY),
    )
    assert report.results[0].status == "failed"


def test_page_menu_is_not_the_note(settings, monkeypatch):
    page = (
        "<html><head><title>Web LLM attacks</title></head><body>"
        "<nav>Products Solutions Research Academy Support Company Customers</nav>"
        "<main><p>Organizations integrate large language models into customer facing products "
        "and expose themselves to web LLM attacks that reach data the attacker cannot reach.</p>"
        "<p>Indirect prompt injection arrives inside content the model reads, not from the user, "
        "and it can turn a normal answer into an action the owner never approved.</p>"
        "<p>The academy labs walk through these attacks one by one, with a real target to try them on "
        "and a defence to close the hole afterwards.</p>"
        "</main></body></html>"
    )
    monkeypatch.setattr(sources, "_get", fake_get({"https://docs.example/": FakeResponse(page)}))
    report = sources.ingest(
        web_settings(settings),
        ["https://docs.example/"],
        build_agent=lambda: (_ for _ in ()).throw(RuntimeError("no model")),
    )
    name = report.kept[0].note.split(":", 1)[1]
    text = (pending_dir(settings) / f"{name}.md").read_text(encoding="utf-8")
    assert "Products Solutions" not in text
    assert "Indirect prompt injection" in text


def test_title_comes_from_the_page_title(settings, monkeypatch):
    page = (
        "<html><head><title>Getting started | Promptfoo</title></head><body>"
        "<p>Promptfoo is a tool for testing and red teaming LLM applications before they ship.</p>"
        "</body></html>"
    )
    monkeypatch.setattr(sources, "_get", fake_get({"https://pf.example/": FakeResponse(page)}))
    report = sources.ingest(
        web_settings(settings),
        ["https://pf.example/"],
        build_agent=lambda: FakeAgent(NOTE_BODY),
    )
    assert report.kept[0].title == "Getting started | Promptfoo"


def test_same_source_is_not_read_twice(settings, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(sources, "_get", fake_get({"https://good.example/": FakeResponse(HTML)}, calls))
    first = sources.ingest(web_settings(settings), ["https://good.example/"], build_agent=lambda: FakeAgent(NOTE_BODY))
    second = sources.ingest(web_settings(settings), ["https://good.example/"], build_agent=lambda: FakeAgent(NOTE_BODY))
    assert first.kept and second.kept == []
    assert "قبل كده" in second.results[0].reason
    assert calls == ["https://good.example/"]


def test_javascript_only_page_says_so(settings, monkeypatch):
    shell = '<html><head><title>App</title></head><body><div id="root"></div><script src="a.js"></script></body></html>'
    monkeypatch.setattr(sources, "_get", fake_get({"https://spa.example/": FakeResponse(shell)}))
    report = sources.ingest(web_settings(settings), ["https://spa.example/"], build_agent=lambda: FakeAgent(NOTE_BODY))
    assert report.results[0].status == "failed"
    assert "جافاسكريبت" in report.results[0].reason


# ---------------- الموافقة ----------------
def test_approve_moves_note_into_memory(settings, monkeypatch):
    monkeypatch.setattr(sources, "_get", fake_get({"https://good.example/": FakeResponse(HTML)}))
    report = sources.ingest(
        web_settings(settings),
        ["https://good.example/"],
        build_agent=lambda: FakeAgent(NOTE_BODY),
    )
    name = report.kept[0].note.split(":", 1)[1]
    ok, message = approve(settings, name)
    assert ok is True and "الذاكرة" in message
    assert not (pending_dir(settings) / f"{name}.md").exists()
    notes = list((settings.memory_dir / "notes").glob("*.md"))
    assert notes, "الملاحظة لازم تكون اتحفظت في notes/"
    saved = notes[0].read_text(encoding="utf-8")
    assert "prompt injection" in saved
    index = (settings.memory_dir / "MEMORY.md").read_text(encoding="utf-8")
    assert "source" in index


def test_approve_still_moves_skills_to_skills(settings):
    from kik.learn import write_learned

    learned = write_learned(settings, "soc lab", "## خطوات\n" + "خطوة عملية. " * 12)
    ok, message = approve(settings, learned.name)
    assert ok is True and "اتفعّلت" in message
    assert (skills_dir(settings) / f"{learned.name}.md").exists()


def test_body_of_strips_frontmatter(settings):
    from kik.learn import write_learned

    learned = write_learned(settings, "topic", "## ملاحظة\n" + "كلام مفيد. " * 12, kind="source-note", origin="https://x.example/")
    body = body_of(learned.path)
    assert body.startswith("## ملاحظة")
    assert "kind:" not in body
    assert learned.name in [path.stem for path in list_pending(settings)]
