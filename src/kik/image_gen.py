"""توليد صور من نص. الملف بيتحفظ جوه data/workspace/images.

IMAGE_MODEL في .env هو اللي بيحدد البروفايدر:
    none                              (مقفول، الافتراضي)
    openai:gpt-image-1
    google:imagen-4.0-generate-001
"""
from __future__ import annotations

import base64
import os
import re
from datetime import datetime
from pathlib import Path

from .config import Settings


class ImageError(RuntimeError):
    pass


def _post_json(url: str, headers: dict, payload: dict, timeout: float = 180.0) -> dict:
    """نقطة واحدة للشبكة، عشان الاختبارات تقدر تعملها monkeypatch."""
    import httpx

    response = httpx.post(url, headers=headers, json=payload, timeout=timeout)
    response.raise_for_status()
    return response.json()


def _get_bytes(url: str, timeout: float = 120.0) -> bytes:
    import httpx

    response = httpx.get(url, timeout=timeout, follow_redirects=True)
    response.raise_for_status()
    return response.content


def slug(text: str, limit: int = 40) -> str:
    cleaned = re.sub(r"[^\w\s-]", "", text or "", flags=re.UNICODE).strip()
    cleaned = re.sub(r"[\s_-]+", "-", cleaned)
    return (cleaned[:limit].strip("-") or "image")


class ImageGenerator:
    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def enabled(self) -> bool:
        return (self.settings.image_model or "").strip().lower() not in {"", "none", "off"}

    def _output_path(self, prompt: str) -> Path:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        return self.settings.images_dir / f"{stamp}-{slug(prompt)}.png"

    def generate(self, prompt: str, out_path: Path | None = None) -> tuple[bool, str]:
        prompt = (prompt or "").strip()
        if not prompt:
            return False, "اكتب وصف الصورة الأول."
        if not self.enabled:
            return False, (
                "مولّد الصور مقفول. لو عايزه، حط في .env سطر زي: "
                "IMAGE_MODEL=openai:gpt-image-1 (ومفتاح OPENAI_API_KEY)."
            )

        target = Path(out_path) if out_path else self._output_path(prompt)
        provider = self.settings.image_model.split(":", 1)[0].strip().lower()
        model = self.settings.image_model.split(":", 1)[1] if ":" in self.settings.image_model else ""

        try:
            if provider == "openai":
                data = self._openai(prompt, model)
            elif provider == "google":
                data = self._google(prompt, model)
            else:
                return False, (
                    f"بروفايدر الصور '{provider}' مش مدعوم. استخدم openai: أو google:."
                )
        except ImageError as exc:
            return False, str(exc)
        except Exception as exc:  # noqa: BLE001
            return False, f"توليد الصورة فشل: {type(exc).__name__}: {exc}"

        if not data:
            return False, "البروفايدر رجع صور فاضية."

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return True, f"اتعملت الصورة ({len(data) // 1024} كيلوبايت) واتحفظت في {target}"

    # ---------- البروفايدرات ----------
    def _openai(self, prompt: str, model: str) -> bytes:
        key = (os.getenv("OPENAI_API_KEY") or "").strip()
        if not key:
            raise ImageError("OPENAI_API_KEY ناقص في .env، ومش هينفع أولّد صورة من غيره.")
        payload = {
            "model": model or "gpt-image-1",
            "prompt": prompt,
            "size": "1024x1024",
            "n": 1,
        }
        result = _post_json(
            "https://api.openai.com/v1/images/generations",
            {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            payload,
        )
        items = result.get("data") or []
        if not items:
            raise ImageError("OpenAI رجع رد مفيهوش صور.")
        first = items[0]
        if first.get("b64_json"):
            return base64.b64decode(first["b64_json"])
        if first.get("url"):
            return _get_bytes(first["url"])
        raise ImageError("رد OpenAI مفيهوش بيانات صورة.")

    def _google(self, prompt: str, model: str) -> bytes:
        key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
        if not key:
            raise ImageError("GEMINI_API_KEY ناقص في .env، ومش هينفع أولّد صورة من غيره.")
        model = model or "imagen-4.0-generate-001"
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:predict?key={key}"
        )
        result = _post_json(
            url,
            {"Content-Type": "application/json"},
            {"instances": [{"prompt": prompt}], "parameters": {"sampleCount": 1}},
        )
        predictions = result.get("predictions") or []
        if not predictions:
            raise ImageError("Google رجع رد مفيهوش صور.")
        encoded = predictions[0].get("bytesBase64Encoded")
        if not encoded:
            raise ImageError("رد Google مفيهوش بيانات صورة.")
        return base64.b64decode(encoded)
