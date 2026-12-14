"""تعديل الصور: عمليات محلية بـ Pillow (من غير مفتاح)، وتعديل بالذكاء الاصطناعي لو فيه مفتاح."""
from __future__ import annotations

import base64
import os
from pathlib import Path

from .config import Settings

OPS = ("resize", "crop", "rotate", "grayscale", "blur", "sharpen", "flip", "text")

FONT_CANDIDATES = (
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/tahoma.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    "/usr/share/fonts/truetype/amiri/Amiri-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)


class ImageEditError(RuntimeError):
    pass


def _pil():
    try:
        from PIL import Image, ImageDraw, ImageFont

        return Image, ImageDraw, ImageFont
    except Exception as exc:  # noqa: BLE001
        raise ImageEditError(
            "مكتبة الصور مش متسطبة. شغّل: pip install -r requirements.txt (فيه Pillow)"
        ) from exc


def shape_arabic(text: str) -> str:
    """عشان العربي يطلع متوصل صح على الصورة."""
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display

        return get_display(arabic_reshaper.reshape(text))
    except Exception:  # noqa: BLE001 - لو المكتبة مش موجودة نكتب زي ما هو
        return text


def find_font() -> str | None:
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return None


def _font(size: int):
    _, _, ImageFont = _pil()
    path = find_font()
    try:
        if path:
            return ImageFont.truetype(path, size)
        return ImageFont.load_default(size=size)
    except Exception:  # noqa: BLE001
        return ImageFont.load_default()


def _open(path: Path):
    Image, _, _ = _pil()
    if not path.exists():
        raise ImageEditError(f"مفيش صورة بالمسار ده: {path}")
    try:
        return Image.open(path).convert("RGB")
    except Exception as exc:  # noqa: BLE001
        raise ImageEditError(f"الملف ده مش صورة مقروءة: {exc}") from exc


def edit_local(
    src: Path,
    out: Path,
    op: str,
    width: int | None = None,
    height: int | None = None,
    degrees: int = 90,
    text: str = "",
    position: str = "bottom",
    font_size: int = 48,
) -> tuple[bool, str]:
    """تعديل بسيط على الديسك: تصغير، قص، لف، أبيض وأسود، تمويه، كتابة."""
    operation = (op or "").strip().lower()
    if operation not in OPS:
        return False, f"عملية مش معروفة: {op}. المتاح: {', '.join(OPS)}"

    try:
        Image, ImageDraw, _ = _pil()
        image = _open(Path(src))
    except ImageEditError as exc:
        return False, str(exc)

    try:
        if operation == "resize":
            if not width:
                return False, "حدد العرض (width) للتصغير."
            ratio = (width / image.width) if image.width else 1
            new_size = (int(width), int(height or image.height * ratio))
            image = image.resize(new_size)
        elif operation == "crop":
            if not (width and height):
                return False, "القص محتاج width و height."
            left = max(0, (image.width - width) // 2)
            top = max(0, (image.height - height) // 2)
            image = image.crop((left, top, left + width, top + height))
        elif operation == "rotate":
            image = image.rotate(int(degrees), expand=True)
        elif operation == "grayscale":
            image = image.convert("L").convert("RGB")
        elif operation == "blur":
            from PIL import ImageFilter

            image = image.filter(ImageFilter.GaussianBlur(radius=3))
        elif operation == "sharpen":
            from PIL import ImageFilter

            image = image.filter(ImageFilter.SHARPEN)
        elif operation == "flip":
            image = image.transpose(Image.FLIP_LEFT_RIGHT)
        elif operation == "text":
            if not (text or "").strip():
                return False, "اكتب النص اللي تحطه على الصورة."
            draw = ImageDraw.Draw(image)
            font = _font(int(font_size))
            label = shape_arabic(text.strip())
            box = draw.textbbox((0, 0), label, font=font)
            text_width, text_height = box[2] - box[0], box[3] - box[1]
            margin = 24
            if position == "top":
                xy = ((image.width - text_width) // 2, margin)
            elif position == "center":
                xy = ((image.width - text_width) // 2, (image.height - text_height) // 2)
            else:
                xy = ((image.width - text_width) // 2, image.height - text_height - margin)
            draw.rectangle(
                [xy[0] - 12, xy[1] - 8, xy[0] + text_width + 12, xy[1] + text_height + 8],
                fill=(0, 0, 0),
            )
            draw.text(xy, label, font=font, fill=(255, 255, 255))

        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        image.save(out)
        return True, f"اتعدلت ({operation}) واتحفظت في {out}"
    except ImageEditError as exc:
        return False, str(exc)
    except Exception as exc:  # noqa: BLE001
        return False, f"التعديل فشل: {type(exc).__name__}: {exc}"


def _post_multipart(url: str, headers: dict, files: dict, data: dict, timeout: float = 180.0):
    """نقطة واحدة للشبكة، عشان الاختبارات تقدر تعملها monkeypatch."""
    import httpx

    response = httpx.post(url, headers=headers, files=files, data=data, timeout=timeout)
    response.raise_for_status()
    return response.json()


def edit_ai(prompt: str, src: Path, out: Path, settings: Settings) -> tuple[bool, str]:
    """تعديل بالذكاء الاصطناعي: بيحتاج مفتاح وموديل صور."""
    from .image_gen import _post_json

    instruction = (prompt or "").strip()
    if not instruction:
        return False, "اكتب المطلوب تعديله في الصورة."
    path = Path(src)
    if not path.exists():
        return False, f"مفيش صورة بالمسار ده: {path}"

    model_name = (settings.image_model or "none").strip()
    if model_name.lower() in {"", "none", "off"}:
        return False, (
            "تعديل الصور بالذكاء الاصطناعي محتاج IMAGE_MODEL في .env "
            "(مثلاً openai:gpt-image-1 أو google:gemini-flash-latest-image)."
        )

    provider = model_name.split(":", 1)[0].lower()
    model = model_name.split(":", 1)[1] if ":" in model_name else ""
    raw = path.read_bytes()

    try:
        if provider == "openai":
            key = (os.getenv("OPENAI_API_KEY") or "").strip()
            if not key:
                return False, "OPENAI_API_KEY ناقص في .env."
            result = _post_multipart(
                "https://api.openai.com/v1/images/edits",
                {"Authorization": f"Bearer {key}"},
                {"image": (path.name, raw, "image/png")},
                {"model": model or "gpt-image-1", "prompt": instruction, "size": "1024x1024"},
            )
            items = result.get("data") or []
            if not items or not items[0].get("b64_json"):
                return False, "OpenAI رجع رد مفيهوش صورة."
            data = base64.b64decode(items[0]["b64_json"])

        elif provider == "google":
            key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
            if not key:
                return False, "GEMINI_API_KEY ناقص في .env."
            target = model or "gemini-flash-latest-image"
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"{target}:generateContent?key={key}"
            )
            result = _post_json(
                url,
                {"Content-Type": "application/json"},
                {
                    "contents": [
                        {
                            "parts": [
                                {"text": instruction},
                                {
                                    "inline_data": {
                                        "mime_type": "image/png",
                                        "data": base64.b64encode(raw).decode(),
                                    }
                                },
                            ]
                        }
                    ]
                },
            )
            candidates = result.get("candidates") or []
            parts = (candidates[0].get("content", {}).get("parts") if candidates else []) or []
            encoded = next(
                (part["inlineData"]["data"] for part in parts if "inlineData" in part), None
            )
            if not encoded:
                return False, "Google رجع رد مفيهوش صورة معدّلة."
            data = base64.b64decode(encoded)
        else:
            return False, f"بروفايدر الصور '{provider}' مش مدعوم للتعديل."

        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        return True, f"اتعدلت بالذكاء الاصطناعي واتحفظت في {out}"
    except Exception as exc:  # noqa: BLE001
        return False, f"تعديل الصورة فشل: {type(exc).__name__}: {str(exc)[:160]}"
