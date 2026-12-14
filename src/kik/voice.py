"""ردود صوتية: بنحوّل الرد لنص مسموع، وبعدين لملف ogg/opus اللي تليجرام بيعرضه فويس نوت.

VOICE_REPLIES=true في .env بيشغّلها. VOICE_BACKEND بيحدد المحرك:
    edge     (مجاني، من غير مفتاح، أصوات عربية كويسة)
    openai   (محتاج OPENAI_API_KEY)
    none     (مقفول)
والتحويل لـ ogg محتاج ffmpeg على الجهاز. لو مش موجود، بنبعت mp3 كملف صوت
والرسالة بتقول كده، بدل ما الرد يضيع.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from .config import Settings

VOICE_MAX_CHARS = 1200


class VoiceError(RuntimeError):
    pass


def _synth_edge(text: str, out_path: Path, voice: str) -> None:
    """edge-tts: مجاني ومن غير مفتاح."""
    import asyncio

    import edge_tts

    async def run() -> None:
        await edge_tts.Communicate(text, voice).save(str(out_path))

    asyncio.run(run())


def _synth_openai(text: str, out_path: Path) -> None:
    import httpx

    key = (os.getenv("OPENAI_API_KEY") or "").strip()
    if not key:
        raise VoiceError("OPENAI_API_KEY ناقص في .env، والصوت متظبط على openai.")
    response = httpx.post(
        "https://api.openai.com/v1/audio/speech",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={
            "model": "gpt-4o-mini-tts",
            "voice": "alloy",
            "input": text,
            "response_format": "mp3",
        },
        timeout=120.0,
    )
    response.raise_for_status()
    out_path.write_bytes(response.content)


def _run_ffmpeg(ffmpeg: str, args: list[str], timeout: float = 120.0) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            [ffmpeg, *args], capture_output=True, text=True, timeout=timeout
        )
    except FileNotFoundError:
        return False, "ffmpeg مش موجود على الجهاز."
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"ffmpeg مشتغلش: {exc}"
    if proc.returncode != 0:
        tail = "\n".join(((proc.stderr or "").strip().splitlines())[-3:])
        return False, f"ffmpeg رجع خطأ: {tail}"
    return True, ""


def ffmpeg_available(settings: Settings) -> bool:
    return shutil.which(settings.ffmpeg_path) is not None


def synthesize(text: str, settings: Settings, out_dir: Path) -> tuple[Path | None, str]:
    """بيرجع (ملف mp3, رسالة)."""
    backend = (settings.voice_backend or "edge").strip().lower()
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = out_dir / f"reply-{stamp}.mp3"

    try:
        if backend == "edge":
            _synth_edge(text, out_path, settings.voice_name)
        elif backend == "piper":
            from .audio_local import synthesize as local_speak

            local_path, local_note = local_speak(text, out_path.with_suffix(".wav"), settings)
            if local_path is None:
                return None, local_note
            return local_path, local_note
        elif backend == "openai":
            _synth_openai(text, out_path)
        elif backend in {"none", "off", ""}:
            return None, "الصوت مقفول (VOICE_BACKEND=none)."
        else:
            return None, f"محرك صوت مش معروف: {backend}"
    except Exception as exc:  # noqa: BLE001
        return None, f"تحويل النص لصوت فشل: {type(exc).__name__}: {exc}"

    if not out_path.exists() or out_path.stat().st_size == 0:
        return None, "المحرك مارجعش ملف صوت."
    return out_path, "تمام"


def to_ogg(src: Path, settings: Settings) -> tuple[Path | None, str]:
    """mp3 -> ogg/opus (اللي تليجرام بيعرضه فويس نوت)."""
    dst = src.with_suffix(".ogg")
    ok, message = _run_ffmpeg(
        settings.ffmpeg_path,
        ["-y", "-i", str(src), "-c:a", "libopus", "-b:a", "48k", "-ar", "48000", "-ac", "1", str(dst)],
    )
    if not ok or not dst.exists():
        return None, message or "التحويل لـ ogg فشل."
    return dst, "تمام"


def make_voice_note(text: str, settings: Settings) -> tuple[Path | None, str]:
    """بيرجع (ملف جاهز للإرسال, ملاحظة). الملف ممكن يكون ogg أو mp3."""
    if not settings.voice_replies:
        return None, "الردود الصوتية مقفولة (VOICE_REPLIES=false)."

    body = (text or "").strip()
    if not body:
        return None, "مفيش نص يتقال."
    if len(body) > VOICE_MAX_CHARS:
        body = body[:VOICE_MAX_CHARS].rstrip() + " ..."

    out_dir = settings.data_dir / "voice"
    mp3, message = synthesize(body, settings, out_dir)
    if mp3 is None:
        return None, message

    ogg, ogg_message = to_ogg(mp3, settings)
    if ogg is None:
        return mp3, f"{ogg_message} (هيتبعت mp3 كملف صوت)"
    try:
        mp3.unlink()
    except OSError:
        pass
    return ogg, "voice"
