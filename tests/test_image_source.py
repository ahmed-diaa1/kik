"""اختبارات الصور الحقيقية: ترخيص يسمح ولا لأ، والنسبة بتتحط."""
from __future__ import annotations

from pathlib import Path

import pytest

from kik import image_source as source_mod
from kik.image_source import fetch_image, license_ok, search_images

PAGE = {
    "query": {
        "pages": {
            "1": {
                "title": "File:Cairo Tower.jpg",
                "imageinfo": [
                    {
                        "thumburl": "https://upload.wikimedia.org/cairo-tower.jpg",
                        "descriptionurl": "https://commons.wikimedia.org/wiki/File:Cairo_Tower.jpg",
                        "mime": "image/jpeg",
                        "extmetadata": {
                            "LicenseShortName": {"value": "CC BY-SA 4.0"},
                            "Artist": {"value": "<a href='#'>Someone</a>"},
                        },
                    }
                ],
            },
            "2": {
                "title": "File:Logo.png",
                "imageinfo": [
                    {
                        "thumburl": "https://upload.wikimedia.org/logo.png",
                        "descriptionurl": "https://commons.wikimedia.org/wiki/File:Logo.png",
                        "mime": "image/png",
                        "extmetadata": {"LicenseShortName": {"value": "Fair use"}},
                    }
                ],
            },
        }
    }
}


class FakeResponse:
    status_code = 200

    def json(self):
        return PAGE


def test_license_rules():
    assert license_ok("CC BY-SA 4.0")
    assert license_ok("Public domain")
    assert not license_ok("Fair use")
    assert not license_ok("All rights reserved")
    assert not license_ok("")


def test_search_marks_usable(settings, monkeypatch):
    monkeypatch.setattr(source_mod, "_api_get", lambda params, s, timeout=20.0: FakeResponse())
    results, error = search_images("cairo tower", settings)
    assert not error
    by_title = {item["title"]: item for item in results}
    assert by_title["Cairo Tower.jpg"]["usable"] is True
    assert by_title["Logo.png"]["usable"] is False
    assert by_title["Cairo Tower.jpg"]["artist"] == "Someone"


def test_fetch_skips_blocked_license(settings, monkeypatch):
    blocked = {"query": {"pages": {"2": PAGE["query"]["pages"]["2"]}}}
    monkeypatch.setattr(
        source_mod, "_api_get",
        lambda params, s, timeout=20.0: type("R", (), {"status_code": 200, "json": lambda self: blocked})(),
    )
    path, message = fetch_image("logo", settings, out_dir=settings.workspace_dir / "images")
    assert path is None
    assert "مش هستخدمها" in message


def test_fetch_downloads_and_returns_credit(settings, monkeypatch, tmp_path):
    monkeypatch.setattr(source_mod, "_api_get", lambda params, s, timeout=20.0: FakeResponse())
    monkeypatch.setattr(
        source_mod, "_download", lambda url, target, timeout=60.0: (target.write_bytes(b"jpeg") or True, "")
    )
    path, credit = fetch_image("cairo tower", settings, out_dir=tmp_path)
    assert path is not None and Path(path).exists()
    assert "CC BY-SA 4.0" in credit
    assert "Someone" in credit
    assert "commons.wikimedia.org" in credit


def test_search_needs_a_query(settings):
    results, error = search_images("  ", settings)
    assert not results and "اكتب الموضوع" in error
