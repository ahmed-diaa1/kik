from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from kik import image_gen as image_mod
from kik.image_gen import ImageGenerator, slug

PNG = b"\x89PNG\r\n\x1a\n-fake"


@pytest.fixture
def active(settings):
    return replace(settings, image_model="openai:gpt-image-1")


def test_disabled_by_default(settings):
    generator = ImageGenerator(settings)
    assert not generator.enabled
    ok, message = generator.generate("لوجو")
    assert not ok and "مقفول" in message


def test_slug():
    assert slug("لوجو Kik بسيط").startswith("لوجو")
    assert slug("") == "image"
    assert "/" not in slug("a/b c")


def test_openai_provider(active, monkeypatch):
    import base64

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    captured = {}

    def fake_post(url, headers, payload, timeout=180.0):
        captured["url"] = url
        captured["payload"] = payload
        return {"data": [{"b64_json": base64.b64encode(PNG).decode()}]}

    monkeypatch.setattr(image_mod, "_post_json", fake_post)
    generator = ImageGenerator(active)
    ok, message = generator.generate("لوجو بسيط")
    assert ok, message
    assert "images" in captured["url"]
    assert captured["payload"]["prompt"] == "لوجو بسيط"
    files = list(active.images_dir.glob("*.png"))
    assert files and files[0].read_bytes() == PNG


def test_google_provider(settings, monkeypatch):
    import base64

    active = replace(settings, image_model="google:imagen-4.0-generate-001")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    def fake_post(url, headers, payload, timeout=180.0):
        assert "imagen-4.0-generate-001" in url
        return {"predictions": [{"bytesBase64Encoded": base64.b64encode(PNG).decode()}]}

    monkeypatch.setattr(image_mod, "_post_json", fake_post)
    ok, message = ImageGenerator(active).generate("صورة تجربة")
    assert ok, message
    assert list(active.images_dir.glob("*.png"))


def test_missing_key_is_reported(active, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    ok, message = ImageGenerator(active).generate("لوجو")
    assert not ok and "OPENAI_API_KEY" in message


def test_unknown_provider(settings):
    active = replace(settings, image_model="midjourney:v6")
    ok, message = ImageGenerator(active).generate("لوجو")
    assert not ok and "مش مدعوم" in message


def test_empty_prompt(active):
    ok, message = ImageGenerator(active).generate("   ")
    assert not ok and "وصف" in message


def test_provider_error_is_reported(active, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    def boom(url, headers, payload, timeout=180.0):
        raise RuntimeError("network down")

    monkeypatch.setattr(image_mod, "_post_json", boom)
    ok, message = ImageGenerator(active).generate("لوجو")
    assert not ok and "network down" in message


def test_generate_image_tool_registers_attachment(call_tool, settings):
    from kik.db import Database
    from kik.stubs import StubImages

    stub = StubImages()
    text = call_tool("generate_image", images=stub, prompt="لوجو Kik")
    assert "هتوصلك الصورة" in text
    assert stub.prompts == ["لوجو Kik"]

    db = Database(settings.db_path)
    db.init()
    attachments = db.pending_attachments("test")
    assert attachments and Path(attachments[0]["path"]).exists()
