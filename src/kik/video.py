"""فيديو محلي بـ ffmpeg: صور + كليبات + نص بيتجمّعوا في mp4.

توليد فيديو من وصف (موديل مدفوع) مش موصول، وسايبنه hook واضح في الآخر.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .config import Settings

DEFAULT_SIZE = (1280, 720)
DEFAULT_SECONDS = 3.0
MAX_SLIDES = 30


def ffmpeg_available(settings: Settings) -> bool:
    return shutil.which(settings.ffmpeg_path) is not None


def _font_path() -> str | None:
    from .image_edit import find_font

    return find_font()


def _font_supports(font_path: str, char: str) -> bool:
    """بنسأل الخط نفسه: بيرسم الحرف ده ولا بيرسم مربع؟"""
    try:
        from PIL import Image, ImageDraw, ImageFont

        font = ImageFont.truetype(font_path, 32)

        def render(sample: str) -> bytes:
            image = Image.new("L", (48, 48), 0)
            ImageDraw.Draw(image).text((0, 0), sample, font=font, fill=255)
            return image.tobytes()

        return render(char) != render("\ue000")  # U+E000 مش موجود في أي خط
    except Exception:  # noqa: BLE001
        return False


def render_text_slide(
    text: str,
    out_png: Path,
    size: tuple[int, int] = DEFAULT_SIZE,
    bg: str = "#101820",
    fg: str = "#ffffff",
    font_size: int = 64,
) -> tuple[Path | None, str]:
    """بيحوّل النص لصورة. بيرجع رسالة واضحة لو مفيش خط عربي على الجهاز."""
    body = (text or "").strip()
    if not body:
        return None, "مفيش نص أكتبه على السلايد."

    try:
        from PIL import Image, ImageDraw

        from .image_edit import shape_arabic

        font_path = _font_path()
        has_arabic = any("\u0600" <= char <= "\u06ff" for char in body)
        if has_arabic and font_path and not _font_supports(font_path, "م"):
            return None, (
                "الخط الموجود على الجهاز مابيدعمش العربي. على ويندوز عادةً Arial موجود "
                "وبيشتغل. على لينكس سطّب: fonts-noto-core أو fonts-kacst."
            )

        from PIL import ImageFont

        try:
            font = ImageFont.truetype(font_path, font_size) if font_path else ImageFont.load_default(size=font_size)
        except Exception:  # noqa: BLE001
            font = ImageFont.load_default()

        image = Image.new("RGB", size, bg)
        draw = ImageDraw.Draw(image)
        label = shape_arabic(body) if has_arabic else body

        # تقسيم النص على سطور حسب العرض
        words = label.split()
        lines: list[str] = []
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            box = draw.textbbox((0, 0), candidate, font=font)
            if box[2] - box[0] <= size[0] - 80 or not current:
                current = candidate
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)

        line_height = font_size + 14
        total = len(lines) * line_height
        y = (size[1] - total) // 2
        for line in lines:
            box = draw.textbbox((0, 0), line, font=font)
            x = (size[0] - (box[2] - box[0])) // 2
            draw.text((x, y), line, font=font, fill=fg)
            y += line_height

        out_png = Path(out_png)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        image.save(out_png)
        return out_png, "تمام"
    except Exception as exc:  # noqa: BLE001
        return None, f"مش قادر أرسم السلايد: {type(exc).__name__}: {exc}"


def _run_ffmpeg(settings: Settings, args: list[str], timeout: float = 300.0) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            [settings.ffmpeg_path, *args], capture_output=True, text=True, timeout=timeout
        )
    except FileNotFoundError:
        return False, "ffmpeg مش موجود على الجهاز."
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"ffmpeg مشتغلش: {exc}"
    if proc.returncode != 0:
        tail = "\n".join(((proc.stderr or "").strip().splitlines())[-4:])
        return False, f"ffmpeg رجع خطأ: {tail}"
    return True, ""


def make_video(
    settings: Settings,
    slides: list[dict[str, Any]],
    out_path: Path,
    music: Path | None = None,
    size: tuple[int, int] = DEFAULT_SIZE,
) -> tuple[bool, str]:
    """slides: [{"image": "path"} أو {"text": "..."} و "seconds" اختياري]."""
    if not ffmpeg_available(settings):
        return False, "مفيش ffmpeg على الجهاز، ومن غيره مفيش فيديو."
    if not slides:
        return False, "مفيش سلايدات."
    if len(slides) > MAX_SLIDES:
        return False, f"عدد السلايدات كبير ({len(slides)}). أقصى حد {MAX_SLIDES}."

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = size

    workdir = Path(tempfile.mkdtemp(prefix="kik-video-"))
    try:
        entries: list[tuple[Path, float]] = []
        for index, slide in enumerate(slides):
            seconds = float(slide.get("seconds") or DEFAULT_SECONDS)
            seconds = max(0.5, min(seconds, 30.0))
            if slide.get("image"):
                image_path = Path(str(slide["image"]))
                if not image_path.exists():
                    return False, f"مفيش صورة بالمسار ده: {image_path}"
                entries.append((image_path.resolve(), seconds))
            elif slide.get("text"):
                png, message = render_text_slide(
                    str(slide["text"]), workdir / f"slide-{index}.png", size=size
                )
                if png is None:
                    return False, message
                entries.append((png.resolve(), seconds))
            else:
                return False, "كل سلايد لازم يكون فيه image أو text."

        listing = workdir / "list.txt"
        lines: list[str] = []
        for path, seconds in entries:
            lines.append(f"file '{path.as_posix()}'")
            lines.append(f"duration {seconds}")
        lines.append(f"file '{entries[-1][0].as_posix()}'")
        listing.write_text("\n".join(lines) + "\n", encoding="utf-8")

        args = ["-y", "-f", "concat", "-safe", "0", "-i", str(listing)]
        if music and Path(music).exists():
            args += ["-i", str(music)]
        args += [
            "-vf",
            (
                f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,format=yuv420p,fps=30"
            ),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
        ]
        if music and Path(music).exists():
            args += ["-c:a", "aac", "-shortest"]
        args.append(str(out_path))

        ok, message = _run_ffmpeg(settings, args)
        if not ok:
            return False, message
        if not out_path.exists() or out_path.stat().st_size == 0:
            return False, "الفيديو ماتعملش (ملف فاضي)."
        return True, f"الفيديو اتعمل: {out_path} ({out_path.stat().st_size // 1024} كيلوبايت)"
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def video_from_prompt(prompt: str, out_path: Path, settings: Settings) -> tuple[bool, str]:
    """hook لموديل توليد فيديو مدفوع (مش موصول بالتصميم).

    عايز توصّله؟ حط في .env: VIDEO_MODEL=اسم-المزود:اسم-الموديل، وبعدين اكتب
    في الدالة دي النداء بتاع المزود (Runway / Pika / Kling / Veo ...) وخُد
    الملف الناتج واحفظه في out_path. لحد ما تعمل ده، الدالة بترجع رسالة واضحة.
    """
    model = (settings.video_model or "none").strip()
    if model.lower() in {"", "none", "off"}:
        return False, (
            "توليد فيديو من وصف مش موصول في النسخة دي. "
            "اللي شغال: تجميع صور وكليبات ونص بـ ffmpeg (أداة make_video). "
            "لو عايز توصّل مزود مدفوع، حط VIDEO_MODEL في .env وكمّل الـ hook في video.py."
        )
    return False, (
        f"VIDEO_MODEL={model} متسجل، بس النداء نفسه لسه مش مكتوب في الكود. "
        "ده hook مقصود: التوصيل محتاج مفتاح ومزود، ومحدش يدفع من غير موافقتك."
    )
