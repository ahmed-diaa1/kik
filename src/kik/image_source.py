"""صور حقيقية من ويكيميديا كومنز، مع الترخيص والاسم اللي لازم يتكتب.

الفكرة: لما الشغل محتاج صورة، بنجيب صورة حقيقية للموضوع ونعدّلها، مش بنخترع
صورة عامة. كل صورة بترجع معاها: الترخيص، وصاحب العمل، ولينك الصفحة — عشان
النسبة تتحط معاها. لو الترخيص مش واضح أو مش بيسمح، بترجع برسالة وخلاص.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from .config import Settings

API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "Mozilla/5.0 (compatible; KikImage/1.0; +https://commons.wikimedia.org)"

ALLOWED_LICENSE_HINTS = (
    "public domain",
    "cc0",
    "cc by",
    "cc-by",
    "cc by-sa",
    "cc-by-sa",
)

BLOCKED_LICENSE_HINTS = ("fair use", "non-free", "all rights reserved")


def _api_get(params: dict[str, Any], settings: Settings, timeout: float = 20.0):
    """نقطة واحدة للشبكة، عشان الاختبارات تعملها monkeypatch."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    return httpx.get(API, params=params, headers=headers, timeout=timeout)


def _download(url: str, target: Path, timeout: float = 60.0) -> tuple[bool, str]:
    try:
        response = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        return False, f"مش قادر أنزّل الصورة: {type(exc).__name__}"
    if response.status_code != 200:
        return False, f"تنزيل الصورة رجع {response.status_code}."
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(response.content)
    if not target.exists() or target.stat().st_size == 0:
        return False, "الصورة نزلت فاضية."
    return True, ""


def _clean(value: str) -> str:
    return re.sub(r"<[^>]+>", "", value or "").strip()


def license_ok(label: str) -> bool:
    text = (label or "").lower()
    if any(word in text for word in BLOCKED_LICENSE_HINTS):
        return False
    return any(word in text for word in ALLOWED_LICENSE_HINTS)


def search_images(query: str, settings: Settings, limit: int = 5) -> tuple[list[dict[str, Any]], str]:
    """بيرجع قايمة صور حقيقية مع بياناتها. مش بينزّل حاجة."""
    clean = (query or "").strip()
    if not clean:
        return [], "اكتب الموضوع اللي تدور على صورة له."
    try:
        response = _api_get(
            {
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrsearch": clean,
                "gsrnamespace": 6,
                "gsrlimit": limit,
                "prop": "imageinfo",
                "iiprop": "url|extmetadata|mime",
                "iiurlwidth": 1600,
            },
            settings,
        )
    except Exception as exc:  # noqa: BLE001
        return [], f"مش قادر أوصل ويكيميديا كومنز: {type(exc).__name__}"
    if getattr(response, "status_code", 0) != 200:
        return [], f"ويكيميديا رجعت {getattr(response, 'status_code', '؟')}."
    try:
        payload = response.json()
    except Exception:  # noqa: BLE001
        return [], "رد ويكيميديا مش JSON مفهوم."

    pages = ((payload.get("query") or {}).get("pages") or {}).values()
    results: list[dict[str, Any]] = []
    for page in pages:
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        license_label = _clean((meta.get("LicenseShortName") or {}).get("value", ""))
        artist = _clean((meta.get("Artist") or {}).get("value", ""))
        results.append(
            {
                "title": _clean(page.get("title", "")).replace("File:", ""),
                "page": info.get("descriptionurl") or "",
                "url": info.get("thumburl") or info.get("url") or "",
                "mime": info.get("mime") or "image/jpeg",
                "license": license_label or "مش معروف",
                "artist": artist or "مش مكتوب",
                "usable": license_ok(license_label),
            }
        )
    results = [item for item in results if item["url"]]
    if not results:
        return [], f"مفيش صور لكلمة \"{clean}\" على كومنز."
    return results, ""


def fetch_image(
    query: str, settings: Settings, out_dir: Path | None = None, index: int = 0
) -> tuple[Path | None, str]:
    """بينزّل أول صورة ترخيصها يسمح، وبيرجع معاها النسبة اللي تتكتب."""
    results, error = search_images(query, settings)
    if error:
        return None, error

    usable = [item for item in results if item["usable"]]
    if not usable:
        labels = ", ".join(sorted({item["license"] for item in results}))
        return None, (
            "الصور اللي لقيتها ترخيصها مش واضح أو مش بيسمح "
            f"({labels}). مش هستخدمها. جرّب كلمة تانية أو صورة من عندك."
        )

    pick = usable[min(index, len(usable) - 1)]
    suffix = ".png" if "png" in pick["mime"] else ".jpg"
    folder = Path(out_dir) if out_dir else Path(settings.workspace_dir) / "images"
    target = folder / f"real-{datetime.now().strftime('%Y%m%d-%H%M%S')}{suffix}"

    ok, message = _download(pick["url"], target)
    if not ok:
        return None, message

    credit = (
        f"الصورة من ويكيميديا كومنز: {pick['title']}\n"
        f"الترخيص: {pick['license']} | صاحب العمل: {pick['artist']}\n"
        f"الصفحة: {pick['page']}\n"
        f"لو استخدمتها في شغل هيطلع لصاحبك، لازم النسبة دي تتحط معاها."
    )
    return target, credit
