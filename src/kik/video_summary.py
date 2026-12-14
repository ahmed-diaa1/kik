"""ملخص فيديو: تفريغ محلي + ملخص بأوقات.

القاعدة: التفريغ محلي افتراضيًا (faster-whisper). مفيش رفع لأي طرف تالت
غير لو صاحب اللابتوب فتح `ALLOW_CLOUD_TRANSCRIBE=true` بنفسه.

المصدر: ملف على الديسك، أو لينك (بينزل بـ yt-dlp لو متسطب — أداة مفتوحة
بتشتغل محليًا). مفيش أي API مدفوع في الطريق.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .config import Settings

CHAPTER_GAP = 8.0
KEY_WORDS = (
    "قرار",
    "الخلاصة",
    "أهم حاجة",
    "المشكلة",
    "الحل",
    "خطوة",
    "بعد كده",
    "النتيجة",
    "decision",
    "the point",
    "key",
    "step",
    "result",
    "problem",
)
MAX_SEGMENTS = 400


def ytdlp_available() -> bool:
    return shutil.which("yt-dlp") is not None


def is_url(source: str) -> bool:
    return (source or "").strip().lower().startswith(("http://", "https://"))


def download(source: str, out_dir: Path, settings: Settings) -> tuple[Path | None, str]:
    """بينزل فيديو من لينك محليًا بـ yt-dlp. بيرجع (المسار، رسالة)."""
    if not ytdlp_available():
        return None, (
            "مش قادر أنزّل من لينك من غير yt-dlp. سطّبه: pip install yt-dlp "
            "(أو حط الملف على الديسك وأنا أشتغل عليه)."
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / "video-source.%(ext)s"
    try:
        proc = subprocess.run(
            ["yt-dlp", "-f", "bestaudio/best", "-o", str(target), source],
            capture_output=True,
            text=True,
            timeout=1800,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"التنزيل فشل: {exc}"
    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or "").strip().splitlines()[-2:])
        return None, f"yt-dlp رجع خطأ: {tail}"
    files = sorted(out_dir.glob("video-source.*"))
    if not files:
        return None, "التنزيل خلص بس مفيش ملف."
    return files[0], ""


def extract_audio(settings: Settings, video: Path, wav: Path) -> tuple[bool, str]:
    """بيحوّل الفيديو لصوت 16k مونو عشان التفريغ."""
    try:
        proc = subprocess.run(
            [
                settings.ffmpeg_path,
                "-y",
                "-i",
                str(video),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-f",
                "wav",
                str(wav),
            ],
            capture_output=True,
            text=True,
            timeout=1800,
        )
    except FileNotFoundError:
        return False, "ffmpeg مش موجود على الجهاز."
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"ffmpeg مشتغلش: {exc}"
    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or "").strip().splitlines()[-3:])
        return False, f"ffmpeg رجع خطأ: {tail}"
    if not wav.exists() or wav.stat().st_size < 2000:
        return False, "الصوت اللي طلع من الفيديو فاضي."
    return True, ""


def stamp(seconds: float) -> str:
    total = int(seconds or 0)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def chapters(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """تقسيم لفصول بالسكوت: كل وقفة طويلة بداية موضوع جديد."""
    if not segments:
        return []
    parts: list[dict[str, Any]] = []
    current = {"start": segments[0]["start"], "texts": [segments[0]["text"]]}
    previous_end = segments[0].get("end", segments[0]["start"])
    for row in segments[1:]:
        if row["start"] - previous_end >= CHAPTER_GAP:
            parts.append(current)
            current = {"start": row["start"], "texts": [row["text"]]}
        else:
            current["texts"].append(row["text"])
        previous_end = row.get("end", row["start"])
    parts.append(current)
    return parts


def key_points(segments: list[dict[str, Any]], limit: int = 8) -> list[dict[str, Any]]:
    picked: list[dict[str, Any]] = []
    for row in segments:
        text = row.get("text", "")
        if any(word in text.lower() for word in KEY_WORDS):
            picked.append(row)
        if len(picked) >= limit:
            break
    return picked


def build_report(
    settings: Settings,
    title: str,
    segments: list[dict[str, Any]],
    plain_text: str = "",
    note: str = "",
) -> tuple[str, Path]:
    lines = [f"# ملخص: {title}", ""]
    if segments:
        duration = segments[-1].get("end", 0)
        lines.append(f"- الطول التقريبي: {stamp(duration)}")
        lines.append(f"- عدد المقاطع: {len(segments)}")
        lines += ["", "## الأجزاء اللي تستاهل (بوقتها)"]
        for row in key_points(segments):
            lines.append(f"- [{stamp(row['start'])}] {row['text']}")
        if len(lines) and lines[-1].endswith("بوقتها)"):
            lines.append("- مفيش جمل مفاتيح واضحة؛ شوف الفصول تحت.")

        lines += ["", "## الفصول"]
        for index, part in enumerate(chapters(segments)[:30], start=1):
            head = " ".join(part["texts"])[:110]
            lines.append(f"{index}. [{stamp(part['start'])}] {head}")

        lines += ["", "## النص الكامل (بوقته)"]
        for row in segments[:MAX_SEGMENTS]:
            lines.append(f"- [{stamp(row['start'])}] {row['text']}")
    else:
        lines += ["", "## النص (من غير أوقات)", plain_text[:6000]]

    if note:
        lines += ["", f"> ملاحظة: {note}"]
    lines += [
        "",
        "> التفريغ اتعمل على الجهاز (faster-whisper). مفيش صوت اترفع لأي خدمة برّه.",
    ]

    body = "\n".join(lines)
    folder = Path(settings.data_dir) / "videos"
    folder.mkdir(parents=True, exist_ok=True)
    safe = "".join(ch for ch in title if ch.isalnum() or ch in " -_")[:40].strip() or "video"
    path = folder / f"{safe}.md"
    path.write_text(body + "\n", encoding="utf-8")
    return body, path


def summarize(
    settings: Settings,
    source: str,
    title: str = "",
    transcriber=None,
) -> tuple[bool, str]:
    """المسار الكامل: مصدر → صوت → تفريغ محلي → ملخص."""
    from .meeting_report import transcribe_segments

    clean = (source or "").strip()
    if not clean:
        return False, "ابعت لينك فيديو أو مسار ملف."

    workdir = Path(tempfile.mkdtemp(prefix="kik-video-summary-"))
    try:
        if is_url(clean):
            video, message = download(clean, workdir, settings)
            if video is None:
                return False, message
            label = title or clean
        else:
            video = Path(clean)
            if not video.exists():
                return False, f"مفيش ملف بالمسار ده: {video}"
            label = title or video.name

        wav = workdir / "audio.wav"
        ok, message = extract_audio(settings, video, wav)
        if not ok:
            return False, message

        segments, note = transcribe_segments(wav, settings)
        plain = ""
        if not segments:
            if transcriber is None:
                from .voice_chat import transcribe

                transcriber = transcribe
            plain, note = transcriber(wav, settings)
            if not plain:
                return False, f"مش قادر أفرّغ الصوت: {note}"

        report, path = build_report(settings, label, segments, plain, note)
        return True, f"{report}\n\n(الملخص اتحفظ في {path})"
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
