"""اختبارات كشّاف المصادر: التقييم، الوزن، المصدر الرسمي، والكوتا."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from kik import scout as scout_mod
from kik.config import load_settings
from kik.scout import (
    Candidate,
    Scout,
    docs_search,
    fire_scout,
    github_search,
    is_official_doc,
    npm_search,
    score_item,
    score_repo,
)

NOW = datetime(2026, 12, 13, tzinfo=timezone.utc)


class FakeResponse:
    def __init__(self, payload=None, status_code=200, text="", headers=None, content_type="application/json"):
        self._payload = payload
        self.status_code = status_code
        self.text = text
        self.headers = {"content-type": content_type, **(headers or {})}
        self.content = text.encode("utf-8")

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


def _repo(name="acme/lib", stars=1200, days_old=10, license_id="MIT", archived=False):
    return {
        "full_name": name,
        "html_url": f"https://github.com/{name}",
        "description": "semantic search over embeddings",
        "stargazers_count": stars,
        "pushed_at": (NOW - timedelta(days=days_old)).isoformat(),
        "license": {"spdx_id": license_id},
        "archived": archived,
        "topics": ["semantic-search"],
    }


def test_archived_repo_is_dropped():
    assert score_repo(_repo(archived=True), ("semantic",), now=NOW) is None


def test_score_repo_has_reasons_and_source():
    candidate = score_repo(_repo(), ("semantic", "embeddings"), now=NOW)
    assert candidate is not None
    assert candidate.source == "github"
    assert candidate.official == "https://github.com/acme/lib"
    assert candidate.score > 60
    assert any("ترخيص" in reason for reason in candidate.reasons)


def test_primary_source_beats_community():
    """نفس الحاجة: GitHub بيغلب Hacker News في التقييم."""
    github_score, _ = score_item(
        source="github",
        title="lib",
        description="semantic search",
        popularity=1200,
        pushed_at=NOW.isoformat(),
        license_id="MIT",
        keywords=("semantic",),
        now=NOW,
    )
    hn_score, _ = score_item(
        source="hackernews",
        title="lib",
        description="semantic search",
        popularity=1200,
        pushed_at=NOW.isoformat(),
        license_id="MIT",
        keywords=("semantic",),
        now=NOW,
    )
    assert github_score > hn_score


def test_copyleft_and_unknown_licences_score_lower():
    open_score, _ = score_item(
        source="github", title="x", description="", popularity=100,
        pushed_at=NOW.isoformat(), license_id="MIT", keywords=(), now=NOW,
    )
    strong_score, _ = score_item(
        source="github", title="x", description="", popularity=100,
        pushed_at=NOW.isoformat(), license_id="AGPL-3.0", keywords=(), now=NOW,
    )
    unknown_score, _ = score_item(
        source="github", title="x", description="", popularity=100,
        pushed_at=NOW.isoformat(), license_id="", keywords=(), now=NOW,
    )
    assert open_score > strong_score
    assert strong_score >= unknown_score


def test_github_search_parses_results(settings, monkeypatch):
    def fake_get(url, params=None, headers=None, timeout=None, follow_redirects=False):
        assert "search/repositories" in url
        assert "archived:false" in params["q"]
        return FakeResponse({"items": [_repo(), _repo("old/thing", days_old=900)]})

    monkeypatch.setattr(scout_mod.httpx, "get", fake_get)
    found, error = github_search("semantic search", settings, now=NOW)
    assert not error
    assert found and found[0].full_name == "acme/lib"


def test_rate_limit_message_says_when(settings, monkeypatch):
    reset = int((NOW + timedelta(minutes=30)).timestamp())

    def fake_get(url, params=None, headers=None, timeout=None, follow_redirects=False):
        return FakeResponse(
            status_code=403,
            headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)},
        )

    monkeypatch.setattr(scout_mod.httpx, "get", fake_get)
    found, error = github_search("anything", settings, now=NOW)
    assert not found
    assert "كوتا" in error and "باقي 0" in error


def test_docs_search_drops_blogs(settings, monkeypatch):
    html = """
    <a class="result__a" href="https://medium.com/@x/some-post">Blog post</a>
    <a class="result__a" href="https://docs.python.org/3/library/asyncio.html">asyncio docs</a>
    <a class="result__a" href="https://requests.readthedocs.io/en/latest/">requests docs</a>
    """

    def fake_get(url, params=None, headers=None, timeout=None, follow_redirects=False):
        return FakeResponse(text=html, content_type="text/html")

    monkeypatch.setattr(scout_mod.httpx, "get", fake_get)
    found, error = docs_search("asyncio", settings, now=NOW)
    assert not error
    hosts = [item.official for item in found]
    assert all("medium.com" not in host for host in hosts)
    assert any("docs.python.org" in host for host in hosts)


def test_is_official_doc():
    assert is_official_doc("https://docs.python.org/3/")
    assert is_official_doc("https://requests.readthedocs.io/")
    assert not is_official_doc("https://medium.com/@someone/post")
    assert not is_official_doc("https://dev.to/someone")


def test_npm_search(settings, monkeypatch):
    payload = {
        "objects": [
            {
                "package": {
                    "name": "left-pad",
                    "description": "pad strings",
                    "license": "MIT",
                    "date": (NOW - timedelta(days=20)).isoformat(),
                    "links": {"npm": "https://www.npmjs.com/package/left-pad",
                              "repository": "https://github.com/stevemao/left-pad"},
                },
                "score": {"final": 0.9},
            }
        ]
    }

    def fake_get(url, params=None, headers=None, timeout=None, follow_redirects=False):
        return FakeResponse(payload)

    monkeypatch.setattr(scout_mod.httpx, "get", fake_get)
    found, error = npm_search("pad", settings, now=NOW)
    assert not error
    assert found[0].official == "https://github.com/stevemao/left-pad"
    assert found[0].license == "MIT"


def test_research_names_sources_and_marks_community(settings, monkeypatch):
    from dataclasses import replace

    settings = replace(settings, allow_web=True)
    def fake_search_all(query, sources=None, now=None):
        return (
            [
                Candidate(
                    source="github", full_name="acme/lib", url="https://github.com/acme/lib",
                    official="https://github.com/acme/lib", stars=900, pushed_at="2026-12-01",
                    license="MIT", description="pdf text extraction", score=88.0,
                ),
                Candidate(
                    source="hackernews", full_name="Ask HN: best pdf lib", url="https://news.ycombinator.com/item?id=1",
                    official="", stars=120, pushed_at="2026-11-01", license="مش معروف",
                    description="", score=44.0,
                ),
            ],
            [],
        )

    scout = Scout(settings)
    monkeypatch.setattr(scout, "search_all", fake_search_all)
    text = scout.research("pdf extraction")
    assert "استخدمت" in text
    assert "المصدر" in text or "https://github.com/acme/lib" in text
    assert "مناقشة" in text  # الـ HN مش مصدر رسمي


def test_run_proposes_only_primary_sources(settings, monkeypatch):
    from dataclasses import replace

    scout = Scout(replace(settings, allow_web=True))
    gap = {
        "id": "documents",
        "title": "قراءة PDF",
        "why": "مابيقراش PDF",
        "query": "pdf extraction",
        "keywords": ("pdf",),
    }
    candidates = [
        Candidate(
            source="github", full_name="acme/pdf", url="https://github.com/acme/pdf",
            official="https://github.com/acme/pdf", stars=2000, pushed_at="2026-12-01",
            license="MIT", description="pdf extraction", score=91.0,
        ),
        Candidate(
            source="hackernews", full_name="random thread", url="https://news.ycombinator.com/item?id=9",
            official="", stars=300, pushed_at="2026-12-01", license="مش معروف",
            description="pdf extraction", score=70.0,
        ),
    ]
    monkeypatch.setattr(scout, "search_all", lambda *a, **k: (candidates, []))
    ok, text = scout.run(gaps=(gap,), now=NOW)
    assert ok
    assert "acme/pdf" in text
    assert "random thread" not in text
    assert "المصدر الرسمي: https://github.com/acme/pdf" in text
    assert "مش هسطّب" in text


def test_run_without_network_is_clear(settings):
    offline = load_settings(load_env=False)
    from dataclasses import replace

    offline = replace(offline, allow_web=False)
    ok, text = Scout(offline).run()
    assert not ok and "ALLOW_WEB" in text


def test_fire_scout_drops_into_inbox(settings, monkeypatch, tmp_path):
    monkeypatch.setenv("OWNER_TELEGRAM_ID", "123456789")
    monkeypatch.setenv("AD_AGENT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENT_MODEL", "stub")
    active = load_settings(load_env=False)
    active.ensure_dirs()

    monkeypatch.setattr(
        Scout, "run", lambda self, gaps=None, per_gap=3, now=None: (True, "مرشح: acme/pdf (MIT)")
    )
    monkeypatch.setattr(Scout, "save_report", lambda self, text: Path(tmp_path / "report.md"))

    assert fire_scout(str(active.db_path))

    from kik.db import Database

    db = Database(active.db_path)
    db.init()
    inbox = db.pending_inbox()
    assert inbox
    assert "acme/pdf" in inbox[0]["prompt"]
    assert inbox[0]["source"] == "scout"


def test_tool_scout_github_uses_stub(settings):
    from dataclasses import replace

    from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
    from pydantic_ai.models.function import FunctionModel

    from kik.agent_factory import build_agent, build_deps
    from kik.stubs import StubGoogle, StubImages, StubScout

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
        return ModelResponse(parts=[ToolCallPart("scout_github", {}, tool_call_id="t1")])

    stub = StubScout()
    deps = build_deps(
        settings, with_scheduler=False, google=StubGoogle(), images=StubImages(), scout=stub
    )
    agent = build_agent(settings, model=FunctionModel(script))
    text = str(agent.run_sync("دور", deps=replace(deps, chat_id="test")).output)
    assert "كشّاف" in text
    assert stub.runs == 1
