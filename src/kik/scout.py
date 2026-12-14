"""كشّاف المصادر: بيدور على حاجة ناقصة عند كيك في أكتر من مصدر، ويقترح بس.

المصادر (والوزن — المصدر الرسمي بيغلب المدونة دايمًا):
- GitHub (1.0): المستودع نفسه هو المصدر الرسمي.
- PyPI و npm (1.0): السجل الرسمي للباكدج.
- Hugging Face (0.95): صفحة الموديل.
- arXiv (0.9): الورقة نفسها.
- توثيق رسمي (0.9): docs.* / readthedocs / developer.* إلخ.
- Hacker News (0.5) وReddit (0.4): مناقشة مجتمع، مش مصدر. لو مالقيناش
  للحاجة مصدر رسمي، بتتكتب "مناقشة بس" ومابتترشحش كأداة.

حدود GitHub API من غير مفتاح: 60 طلب/ساعة للـ core و10 بحث/دقيقة.
بمفتاح (`GITHUB_TOKEN`): 5000/ساعة و30 بحث/دقيقة. الكشّاف بيعمل بحث واحد
لكل فجوة، يعني مرة كل أسبوع مابيقربش من الحدود. لو الحد خلص بيقولك امتى يرجع.

مابيسطّبش أي حاجة. بيسيب اقتراح في صندوق الوارد، والتسطيب قرار صاحبه.
"""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path
from typing import Any

import httpx

from .config import Settings

API = "https://api.github.com"
SEARCH_URL = f"{API}/search/repositories"
NPM_SEARCH = "https://registry.npmjs.org/-/v1/search"
HF_SEARCH = "https://huggingface.co/api/models"
ARXIV_API = "http://export.arxiv.org/api/query"
HN_SEARCH = "https://hn.algolia.com/api/v1/search"
REDDIT_SEARCH = "https://www.reddit.com/search.json"
DDG_HTML = "https://html.duckduckgo.com/html/"

DEFAULT_MIN_STARS = 300
MAX_AGE_DAYS = 400
PER_PAGE = 5
PER_GAP = 3

USER_AGENT = "Mozilla/5.0 (compatible; KikScout/1.0)"

# وزن كل مصدر: الرسمي 1.0، والمجتمع نص وزن
SOURCE_WEIGHTS = {
    "github": 1.0,
    "pypi": 1.0,
    "npm": 1.0,
    "huggingface": 0.95,
    "arxiv": 0.9,
    "docs": 0.9,
    "hackernews": 0.5,
    "reddit": 0.4,
}

SOURCE_LABELS = {
    "github": "GitHub",
    "pypi": "PyPI",
    "npm": "npm",
    "huggingface": "Hugging Face",
    "arxiv": "arXiv",
    "docs": "توثيق رسمي",
    "hackernews": "Hacker News",
    "reddit": "Reddit",
}

PRIMARY_SOURCES = {"github", "pypi", "npm", "huggingface", "arxiv", "docs"}

OFFICIAL_DOC_HOSTS = (
    "docs.",
    "readthedocs.io",
    "developer.",
    "platform.",
    "pypi.org",
    "npmjs.com",
    "github.com",
    "huggingface.co",
    "arxiv.org",
    "python.org",
    "microsoft.com",
    "google.com",
)
BLOG_HOSTS = (
    "medium.com",
    "dev.to",
    "substack.com",
    "hashnode.",
    "linkedin.com",
    "youtube.com",
    "youtu.be",
    "towardsdatascience.com",
    "betterprogramming.pub",
)

PERMISSIVE = {
    "mit",
    "apache-2.0",
    "bsd-2-clause",
    "bsd-3-clause",
    "isc",
    "0bsd",
    "unlicense",
    "cc0-1.0",
    "wtfpl",
}
WEAK_COPYLEFT = {"mpl-2.0", "lgpl-2.1", "lgpl-3.0", "epl-2.0", "eupl-1.2"}
STRONG_COPYLEFT = {"gpl-2.0", "gpl-3.0", "agpl-3.0"}

GAPS: tuple[dict[str, Any], ...] = (
    {
        "id": "vector_memory",
        "title": "بحث دلالي في الذاكرة (embeddings بدل كلمات)",
        "why": "دلوقتي استرجاع الذاكرة بالكلمات، فلو سأل بصيغة تانية مابيلاقيش.",
        "query": "local embeddings semantic search",
        "keywords": ("embedding", "vector", "semantic", "rag", "faiss", "chroma", "sqlite-vec"),
    },
    {
        "id": "documents",
        "title": "قراءة PDF وWord",
        "why": "بيقرا نص بس؛ أي عقد أو فاتورة PDF مش بيقدر يفتحها.",
        "query": "pdf text extraction python",
        "keywords": ("pdf", "docx", "document", "extract", "parse", "ocr"),
    },
    {
        "id": "ocr_arabic",
        "title": "OCR عربي للصور",
        "why": "بيشوف الصورة بموديل، بس مابيقراش نص عربي مطبوع فيها بدقة.",
        "query": "arabic ocr text recognition",
        "keywords": ("ocr", "arabic", "tesseract", "recognition"),
    },
    {
        "id": "browser",
        "title": "تصفح المواقع اللي مالهاش API",
        "why": "بيجيب صفحات نصية بس؛ أي موقع محتاج كليك أو تسجيل دخول واقف.",
        "query": "browser automation playwright",
        "keywords": ("browser", "playwright", "selenium", "automation"),
    },
    {
        "id": "dates",
        "title": "فهم التواريخ والمواعيد بالكلام",
        "why": "لو قال \"بعد بكرة الصبح\"، كيك بيحسبها لوحده وممكن يغلط.",
        "query": "natural language date parser",
        "keywords": ("date", "time", "parser", "natural language", "chrono"),
    },
    {
        "id": "local_model",
        "title": "موديل محلي على اللابتوب",
        "why": "كل حاجة محتاجة نت ومفتاح؛ موديل محلي يخلي كيك يشتغل من غير فلوس.",
        "query": "local llm inference",
        "keywords": ("llm", "local", "ollama", "llama.cpp", "inference", "gguf"),
    },
)


@dataclass
class Candidate:
    source: str
    full_name: str
    url: str
    official: str
    stars: int
    pushed_at: str
    license: str
    description: str
    topics: list[str] = field(default_factory=list)
    score: float = 0.0
    reasons: list[str] = field(default_factory=list)

    @property
    def primary(self) -> bool:
        return self.source in PRIMARY_SOURCES and bool(self.official)

    @property
    def label(self) -> str:
        return SOURCE_LABELS.get(self.source, self.source)


def _parse_date(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat((value or "").replace("Z", "+00:00"))
    except ValueError:
        return None


def days_since(value: str, now: datetime | None = None) -> int | None:
    moment = _parse_date(value)
    if moment is None:
        return None
    reference = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return max(0, (reference - moment).days)


def license_bucket(license_id: str) -> tuple[str, float]:
    key = (license_id or "").strip().lower()
    if key in PERMISSIVE:
        return "مفتوح", 20.0
    if key in WEAK_COPYLEFT:
        return "copyleft خفيف", 12.0
    if key in STRONG_COPYLEFT:
        return "copyleft قوي", 4.0
    return "مش معروف", 2.0


def host_of(url: str) -> str:
    match = re.match(r"https?://([^/]+)", (url or "").strip())
    return match.group(1).lower() if match else ""


def is_official_doc(url: str) -> bool:
    host = host_of(url)
    if not host:
        return False
    if any(host.endswith(blog) or blog in host for blog in BLOG_HOSTS):
        return False
    return any(host.startswith(prefix) or prefix in host for prefix in OFFICIAL_DOC_HOSTS)


def score_item(
    *,
    source: str,
    title: str,
    description: str,
    popularity: int,
    pushed_at: str,
    license_id: str,
    keywords: tuple[str, ...],
    now: datetime | None = None,
) -> tuple[float, list[str]]:
    """تقييم من 100 قبل وزن المصدر."""
    stars_score = min(40.0, 10.0 * math.log10(1 + max(int(popularity or 0), 0)))

    age = days_since(pushed_at, now)
    if age is None:
        age = 9999
    if age <= 30:
        recency_score, recency_label = 25.0, "آخر تحديث أقل من شهر"
    elif age <= 90:
        recency_score, recency_label = 20.0, f"آخر تحديث {age} يوم"
    elif age <= 180:
        recency_score, recency_label = 12.0, f"آخر تحديث {age} يوم"
    elif age <= MAX_AGE_DAYS:
        recency_score, recency_label = 5.0, f"آخر تحديث {age} يوم"
    else:
        recency_score, recency_label = 0.0, f"ماتحدّثش من {age} يوم"

    _, license_score = license_bucket(license_id)

    text = f"{title} {description}".lower()
    hits = sum(1 for word in keywords if word.lower() in text)
    fit_score = min(15.0, 5.0 * hits)

    raw = stars_score + recency_score + license_score + fit_score
    weighted = round(raw * SOURCE_WEIGHTS.get(source, 0.5), 1)
    reasons = [
        recency_label,
        f"ترخيص {license_id or 'مفيش ترخيص مكتوب'}",
        f"ملاءمة {hits}/{len(keywords)}",
        f"وزن المصدر {SOURCE_WEIGHTS.get(source, 0.5)}",
    ]
    return weighted, reasons


def score_repo(
    repo: dict[str, Any], keywords: tuple[str, ...], now: datetime | None = None
) -> Candidate | None:
    """مستودع GitHub واحد. بيرجع None لو archived."""
    if repo.get("archived"):
        return None
    license_id = ((repo.get("license") or {}) or {}).get("spdx_id") or ""
    if license_id.upper() == "NOASSERTION":
        license_id = ""
    url = str(repo.get("html_url") or "")
    score, reasons = score_item(
        source="github",
        title=str(repo.get("full_name") or ""),
        description=str(repo.get("description") or ""),
        popularity=int(repo.get("stargazers_count") or 0),
        pushed_at=str(repo.get("pushed_at") or ""),
        license_id=license_id,
        keywords=keywords,
        now=now,
    )
    return Candidate(
        source="github",
        full_name=str(repo.get("full_name") or ""),
        url=url,
        official=url,
        stars=int(repo.get("stargazers_count") or 0),
        pushed_at=str(repo.get("pushed_at") or "")[:10],
        license=license_id or "مفيش ترخيص مكتوب",
        description=str(repo.get("description") or "").strip(),
        topics=list(repo.get("topics") or []),
        score=score,
        reasons=reasons,
    )


def api_get(
    url: str,
    params: dict[str, Any],
    settings: Settings,
    timeout: float = 20.0,
    headers: dict[str, str] | None = None,
) -> tuple[Any, str]:
    """طلب واحد. بيرجع (JSON أو None، رسالة الخطأ بالعربي)."""
    final_headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": USER_AGENT,
    }
    token = (getattr(settings, "github_token", "") or "").strip()
    if token and "api.github.com" in url:
        final_headers["Authorization"] = f"Bearer {token}"
    if headers:
        final_headers.update(headers)

    try:
        response = httpx.get(
            url, params=params, headers=final_headers, timeout=timeout, follow_redirects=True
        )
    except Exception as exc:  # noqa: BLE001
        return None, f"مش قادر أوصل {host_of(url) or url}: {type(exc).__name__}"

    if response.status_code in (403, 429):
        remaining = response.headers.get("x-ratelimit-remaining", "؟")
        reset = response.headers.get("x-ratelimit-reset")
        when = ""
        if reset:
            try:
                moment = datetime.fromtimestamp(int(reset), tz=timezone.utc).astimezone()
                when = f" هيرجع حوالي {moment.strftime('%H:%M')}"
            except (ValueError, OSError):
                when = ""
        return None, f"{host_of(url)} وقفني (كوتا/حد معدل). باقي {remaining}{when}."
    if response.status_code != 200:
        return None, f"{host_of(url)} رجع {response.status_code}."
    content_type = (response.headers.get("content-type") or "").lower()
    if "json" in content_type:
        try:
            return response.json(), ""
        except Exception:  # noqa: BLE001
            return None, f"رد {host_of(url)} مش JSON مفهوم."
    return response, ""


# ----------------------------- المصادر -----------------------------


def github_search(
    query: str, settings: Settings, per_page: int = PER_PAGE, now: datetime | None = None
) -> tuple[list[Candidate], str]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)).strftime("%Y-%m-%d")
    payload, error = api_get(
        SEARCH_URL,
        {
            "q": f"{query} stars:>={DEFAULT_MIN_STARS} pushed:>={cutoff} archived:false",
            "sort": "stars",
            "order": "desc",
            "per_page": per_page,
        },
        settings,
    )
    if payload is None:
        return [], error
    items = payload.get("items") if isinstance(payload, dict) else None
    out: list[Candidate] = []
    for repo in items or []:
        candidate = score_repo(repo, tuple(query.lower().split()), now=now)
        if candidate is not None:
            out.append(candidate)
    out.sort(key=lambda item: item.score, reverse=True)
    return out, ""


def npm_search(query: str, settings: Settings, size: int = 5, now: datetime | None = None) -> tuple[list[Candidate], str]:
    payload, error = api_get(NPM_SEARCH, {"text": query, "size": size}, settings)
    if payload is None:
        return [], error
    out: list[Candidate] = []
    for entry in (payload or {}).get("objects") or []:
        package = entry.get("package") or {}
        name = str(package.get("name") or "")
        links = package.get("links") or {}
        license_id = str(package.get("license") or "")
        score, reasons = score_item(
            source="npm",
            title=name,
            description=str(package.get("description") or ""),
            popularity=int(entry.get("downloads", {}).get("monthly") or 0)
            or int(round(float((entry.get("score") or {}).get("final") or 0) * 1000)),
            pushed_at=str(package.get("date") or ""),
            license_id=license_id,
            keywords=tuple(query.lower().split()),
            now=now,
        )
        official = str(links.get("repository") or links.get("homepage") or links.get("npm") or "")
        out.append(
            Candidate(
                source="npm",
                full_name=name,
                url=str(links.get("npm") or f"https://www.npmjs.com/package/{name}"),
                official=official,
                stars=0,
                pushed_at=str(package.get("date") or "")[:10],
                license=license_id or "مفيش ترخيص مكتوب",
                description=str(package.get("description") or "").strip(),
                score=score,
                reasons=reasons,
            )
        )
    out.sort(key=lambda item: item.score, reverse=True)
    return out, ""


def huggingface_search(query: str, settings: Settings, limit: int = 5, now: datetime | None = None) -> tuple[list[Candidate], str]:
    payload, error = api_get(
        HF_SEARCH,
        {"search": query, "sort": "downloads", "direction": -1, "limit": limit},
        settings,
    )
    if payload is None:
        return [], error
    out: list[Candidate] = []
    for model in payload if isinstance(payload, list) else []:
        model_id = str(model.get("modelId") or model.get("id") or "")
        tags = [str(tag) for tag in (model.get("tags") or [])]
        license_id = next((tag.split(":", 1)[1] for tag in tags if tag.startswith("license:")), "")
        score, reasons = score_item(
            source="huggingface",
            title=model_id,
            description=" ".join(tags),
            popularity=int(model.get("downloads") or 0),
            pushed_at=str(model.get("lastModified") or ""),
            license_id=license_id,
            keywords=tuple(query.lower().split()),
            now=now,
        )
        url = f"https://huggingface.co/{model_id}"
        out.append(
            Candidate(
                source="huggingface",
                full_name=model_id,
                url=url,
                official=url,
                stars=int(model.get("likes") or 0),
                pushed_at=str(model.get("lastModified") or "")[:10],
                license=license_id or "مفيش ترخيص مكتوب",
                description=" ".join(tags)[:200],
                topics=tags[:8],
                score=score,
                reasons=reasons,
            )
        )
    out.sort(key=lambda item: item.score, reverse=True)
    return out, ""


def arxiv_search(query: str, settings: Settings, limit: int = 5, now: datetime | None = None) -> tuple[list[Candidate], str]:
    response, error = api_get(
        ARXIV_API,
        {
            "search_query": f"all:{query}",
            "sortBy": "submittedDate",
            "sortOrder": "descending",
            "max_results": limit,
        },
        settings,
    )
    if response is None:
        return [], error
    try:
        root = ET.fromstring(getattr(response, "text", ""))
    except ET.ParseError:
        return [], "رد arXiv مش XML مفهوم."
    namespace = {"atom": "http://www.w3.org/2005/Atom"}
    out: list[Candidate] = []
    for entry in root.findall("atom:entry", namespace):
        title = (entry.findtext("atom:title", default="", namespaces=namespace) or "").strip()
        summary = (entry.findtext("atom:summary", default="", namespaces=namespace) or "").strip()
        published = entry.findtext("atom:published", default="", namespaces=namespace) or ""
        link = ""
        for node in entry.findall("atom:link", namespace):
            if node.get("rel") == "alternate" or not link:
                link = node.get("href") or link
        score, reasons = score_item(
            source="arxiv",
            title=title,
            description=summary,
            popularity=0,
            pushed_at=published,
            license_id="",
            keywords=tuple(query.lower().split()),
            now=now,
        )
        out.append(
            Candidate(
                source="arxiv",
                full_name=title[:90],
                url=link,
                official=link,
                stars=0,
                pushed_at=published[:10],
                license="شوف الورقة",
                description=summary[:200],
                score=score,
                reasons=reasons,
            )
        )
    out.sort(key=lambda item: item.score, reverse=True)
    return out, ""


def hackernews_search(query: str, settings: Settings, limit: int = 5, now: datetime | None = None) -> tuple[list[Candidate], str]:
    payload, error = api_get(
        HN_SEARCH, {"query": query, "tags": "story", "hitsPerPage": limit}, settings
    )
    if payload is None:
        return [], error
    out: list[Candidate] = []
    for hit in (payload or {}).get("hits") or []:
        title = str(hit.get("title") or "")
        target = str(hit.get("url") or "")
        official = target if (target and is_official_doc(target)) else ""
        score, reasons = score_item(
            source="hackernews",
            title=title,
            description=str(hit.get("story_text") or "")[:300],
            popularity=int(hit.get("points") or 0),
            pushed_at=str(hit.get("created_at") or ""),
            license_id="",
            keywords=tuple(query.lower().split()),
            now=now,
        )
        out.append(
            Candidate(
                source="hackernews",
                full_name=title[:90],
                url=f"https://news.ycombinator.com/item?id={hit.get('objectID')}",
                official=official,
                stars=int(hit.get("points") or 0),
                pushed_at=str(hit.get("created_at") or "")[:10],
                license="مش معروف",
                description=str(hit.get("story_text") or "")[:200],
                score=score,
                reasons=reasons,
            )
        )
    out.sort(key=lambda item: item.score, reverse=True)
    return out, ""


def reddit_search(query: str, settings: Settings, limit: int = 5, now: datetime | None = None) -> tuple[list[Candidate], str]:
    payload, error = api_get(
        REDDIT_SEARCH, {"q": query, "sort": "top", "t": "year", "limit": limit}, settings
    )
    if payload is None:
        return [], error
    out: list[Candidate] = []
    children = ((payload or {}).get("data") or {}).get("children") or []
    for child in children:
        data = child.get("data") or {}
        title = str(data.get("title") or "")
        target = str(data.get("url") or "")
        official = target if (target and is_official_doc(target)) else ""
        score, reasons = score_item(
            source="reddit",
            title=title,
            description=str(data.get("selftext") or "")[:300],
            popularity=int(data.get("score") or 0),
            pushed_at=datetime.fromtimestamp(
                int(data.get("created_utc") or 0), tz=timezone.utc
            ).isoformat()
            if data.get("created_utc")
            else "",
            license_id="",
            keywords=tuple(query.lower().split()),
            now=now,
        )
        out.append(
            Candidate(
                source="reddit",
                full_name=title[:90],
                url=f"https://www.reddit.com{data.get('permalink') or ''}",
                official=official,
                stars=int(data.get("score") or 0),
                pushed_at="",
                license="مش معروف",
                description=str(data.get("selftext") or "")[:200],
                score=score,
                reasons=reasons,
            )
        )
    out.sort(key=lambda item: item.score, reverse=True)
    return out, ""


def docs_search(query: str, settings: Settings, limit: int = 5, now: datetime | None = None) -> tuple[list[Candidate], str]:
    """بحث في التوثيق الرسمي بس. المدونات بتترمي، مش بتترشح."""
    response, error = api_get(DDG_HTML, {"q": f"{query} docs"}, settings)
    if response is None:
        return [], error
    html = getattr(response, "text", "") or ""
    pattern = re.compile(
        r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>',
        re.S,
    )
    out: list[Candidate] = []
    for match in pattern.finditer(html):
        title = unescape(re.sub(r"<[^>]+>", "", match.group("title"))).strip()
        href = unescape(match.group("href"))
        if not title or not href.startswith("http"):
            continue
        if not is_official_doc(href):
            continue
        score, reasons = score_item(
            source="docs",
            title=title,
            description=href,
            popularity=0,
            pushed_at="",
            license_id="",
            keywords=tuple(query.lower().split()),
            now=now,
        )
        out.append(
            Candidate(
                source="docs",
                full_name=title[:90],
                url=href,
                official=href,
                stars=0,
                pushed_at="",
                license="شوف صفحة التوثيق",
                description=href,
                score=score,
                reasons=reasons,
            )
        )
        if len(out) >= limit:
            break
    out.sort(key=lambda item: item.score, reverse=True)
    return out, ""


class Scout:
    """الكشّاف ككائن، عشان الاختبارات والتجربة يحطوا مكانه نسخة وهمية."""

    def __init__(self, settings: Settings):
        self.settings = settings

    # ---------- بحث متعدد المصادر ----------
    def search_all(
        self,
        query: str,
        sources: tuple[str, ...] = ("github", "docs", "hackernews", "npm", "huggingface"),
        now: datetime | None = None,
    ) -> tuple[list[Candidate], list[str]]:
        found: list[Candidate] = []
        problems: list[str] = []
        for source in sources:
            if source == "github":
                items, error = github_search(query, self.settings, now=now)
            elif source == "npm":
                items, error = npm_search(query, self.settings, now=now)
            elif source == "huggingface":
                items, error = huggingface_search(query, self.settings, now=now)
            elif source == "arxiv":
                items, error = arxiv_search(query, self.settings, now=now)
            elif source == "hackernews":
                items, error = hackernews_search(query, self.settings, now=now)
            elif source == "reddit":
                items, error = reddit_search(query, self.settings, now=now)
            elif source == "docs":
                items, error = docs_search(query, self.settings, now=now)
            else:
                continue
            if error:
                problems.append(f"{SOURCE_LABELS.get(source, source)}: {error}")
                continue
            found.extend(items)

        seen: set[str] = set()
        unique: list[Candidate] = []
        for item in sorted(found, key=lambda entry: entry.score, reverse=True):
            key = item.official or item.url
            if key in seen:
                continue
            seen.add(key)
            unique.append(item)
        return unique, problems

    # ---------- التوثيق الرسمي لمكتبة معينة ----------
    def trace_official(self, name: str) -> tuple[str, str, str]:
        """بيدور على المصدر الرسمي لباكدج بايثون: (اللينك، الترخيص، ملاحظة)."""
        payload, error = api_get(f"https://pypi.org/pypi/{name}/json", {}, self.settings)
        if payload is None:
            return "", "", error
        info = (payload or {}).get("info") or {}
        urls = info.get("project_urls") or {}
        homepage = (
            urls.get("Source")
            or urls.get("Repository")
            or urls.get("Homepage")
            or info.get("home_page")
            or ""
        )
        license_id = str(info.get("license") or "")[:40]
        return str(homepage), license_id, ""

    # ---------- الدورة الكاملة للفجوات ----------
    def run(
        self,
        gaps: tuple[dict[str, Any], ...] | None = None,
        per_gap: int = PER_GAP,
        now: datetime | None = None,
    ) -> tuple[bool, str]:
        if not getattr(self.settings, "allow_web", True):
            return False, "النت مقفول (ALLOW_WEB=false)، فالكشّاف مابيقدرش يدور."

        lines: list[str] = []
        problems: list[str] = []
        seen: set[str] = set()

        for gap in gaps or GAPS:
            found, errors = self.search_all(
                gap["query"], sources=("github", "docs", "hackernews"), now=now
            )
            problems.extend(f"- {gap['title']}: {err}" for err in errors)

            keywords = tuple(gap["keywords"])
            filtered = [
                item
                for item in found
                if item.primary and any(word in f"{item.full_name} {item.description}".lower() for word in keywords)
            ]
            picked = [item for item in filtered if item.official not in seen][:per_gap]
            for item in picked:
                seen.add(item.official)
            if not picked:
                problems.append(f"- {gap['title']}: مفيش حاجة بمصدر رسمي عدّت الشروط النهارده.")
                continue

            lines.append(f"\n**{gap['title']}** — {gap['why']}")
            for item in picked:
                lines.append(
                    f"- {item.full_name} ({item.label}، {item.stars or '—'}، {item.license}، "
                    f"{item.pushed_at or '—'}) — تقييم {item.score}/100\n"
                    f"  المصدر الرسمي: {item.official}\n"
                    f"  {item.description[:140]}"
                )

        if not lines:
            return False, "الكشّاف ماجابش نتايج بمصدر رسمي:\n" + "\n".join(problems or ["مفيش نتايج."])

        header = (
            "كشّاف المصادر: فجوات عندي ومرشحين من مصادر رسمية "
            "(GitHub / توثيق رسمي / PyPI / npm / Hugging Face / arXiv)."
        )
        footer = (
            "\n\nكل مرشح مكتوب جانبه مصدره الرسمي وترخيصه. "
            "المناقشات (Hacker News/Reddit) مش بترشح كأداة لو ملهاش مصدر رسمي. "
            "مش هسطّب حاجة لوحدي: التسطيب قرارك."
        )
        body = header + "\n" + "\n".join(lines)
        if problems:
            body += "\n\nماحصلش:\n" + "\n".join(problems)
        return True, body + footer

    # ---------- بحث حر لمهمة معينة ----------
    def research(self, topic: str, now: datetime | None = None) -> str:
        """بحث واسع: أكتر من مصدر، وبيقول استخدم ايه."""
        clean = (topic or "").strip()
        if not clean:
            return "اكتب الموضوع اللي أدور عليه."
        if not getattr(self.settings, "allow_web", True):
            return "النت مقفول (ALLOW_WEB=false)."

        sources = ("github", "docs", "huggingface", "npm", "arxiv", "hackernews")
        found, problems = self.search_all(clean, sources=sources, now=now)
        used = [SOURCE_LABELS[s] for s in sources if not any(p.startswith(SOURCE_LABELS[s]) for p in problems)]

        if not found:
            return "مفيش نتايج. " + (" | ".join(problems) if problems else "")

        lines = [f"بحث عن \"{clean}\" — استخدمت: {', '.join(used) or 'مفيش مصدر راضي يرد'}."]
        for item in found[:8]:
            mark = "" if item.primary else " (مناقشة، مش مصدر رسمي)"
            lines.append(
                f"- [{item.label}]{mark} {item.full_name} — تقييم {item.score}/100، "
                f"ترخيص {item.license}\n  {item.official or item.url}\n  {item.description[:120]}"
            )
        if problems:
            lines.append("ماحصلش: " + " | ".join(problems))
        lines.append("المصادر مكتوبة جانب كل سطر. متقولش معلومة من غير ما تعرف مصدرها.")
        return "\n".join(lines)

    def save_report(self, text: str) -> Path:
        folder = Path(self.settings.data_dir) / "scout"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"scout-{datetime.now().strftime('%Y-%m-%d')}.md"
        path.write_text(text + "\n", encoding="utf-8")
        return path


SCOUT_JOB_ID = "kik-github-scout"


def fire_scout(db_path: str | None = None) -> bool:
    """بيتنفذ جوه المجدول: يدور ويحط الاقتراح في صندوق الوارد."""
    from .config import load_settings
    from .db import Database

    settings = load_settings()
    db = Database(Path(db_path) if db_path else settings.db_path)
    db.init()

    from .offline import defer_if_offline

    if defer_if_offline(settings, "scout", {}, "كشّاف المكتبات كان مستني النت"):
        return False

    scout = Scout(settings)
    ok, text = scout.run()
    if ok:
        scout.save_report(text)

    target = str(settings.owner_ids[0]) if settings.owner_ids else ""
    if not target:
        return False

    if ok:
        prompt = (
            "دي نتيجة كشّاف المصادر اللي بيدور لوحده. بلّغ صاحبك بيها في 5 سطور بالكتير: "
            "أهم مرشح لكل فجوة، ومصدره الرسمي، وترخيصه، وإنك مش هتسطّب حاجة من غير موافقته. "
            "انقل الأرقام والأسماء زي ما هي من غير ما تزوّد حاجة من عندك.\n\n" + text
        )
    else:
        prompt = f"كشّاف المصادر ماقدرش يشتغل النهارده. قول لصاحبه السبب ده باختصار:\n{text}"

    db.enqueue(target, prompt, source="scout")
    return True
