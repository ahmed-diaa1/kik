"""تفريغ الصوت بمزود الموديل اللي صاحب الحساب بيدفع له بالفعل.

ليه المسار ده: التفريغ المحلي (faster-whisper) اختياري وتقيل — مكتبة وموديل
بحجم مئات الميجا — و Whisper API خدمة تانية بمفتاح تاني واشتراك تاني. جوجل
عندها موديل تفريغ مخصص (`gemini-transcribe-1`) بيشتغل على نفس المفتاح اللي
كيك شغال بيه، فمفيش خدمة جديدة ولا اشتراك جديد.

القواعد كلها كود، مش سطور في البرومبت:
- الطول والحجم بيتقاسوا **قبل** الإرسال، والسقوف معروفة وبتتقال في الرسالة.
- الصيغة اللي الموديل مايقبلهاش بتتحول بـ ffmpeg، ولو ffmpeg مش موجود الرسالة
  بتقول كده بالاسم بدل ما تفشل بصيغة غامضة.
- التسجيل الأطول من سقف الطلب بيتقسم أجزاء، وكل جزء بيتفرّغ لوحده.
- رفض الـAPI بيتحوّل لسبب بالعربي: مفتاح، حصة، صيغة، حجم، موديل مش موجود.
- التكلفة بتتحسب من ثواني الصوت وبتتسجل في `data/stt_usage.jsonl`.
- مفيش كلام في التسجيل ≠ فشل: بنقول مفيش كلام واضح، ومابنخمّنش نص.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import wave
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

DEFAULT_MODEL = "gemini-transcribe-1"

# سقف الطلب الواحد في Gemini هو 20 ميجا للطلب كله، و base64 بيزوّد الحجم
# التلت، فبنوقف عند 14 ميجا للبايت الأصلي.
INLINE_MAX_BYTES = 20 * 1024 * 1024
SAFE_INLINE_BYTES = 14 * 1024 * 1024
# سقف الموديل نفسه: 8 ساعات للطلب الواحد.
MODEL_MAX_SECONDS = 8 * 3600.0

# أسعار التفريغ في جوجل (دولار لكل مليون توكِن، من صفحة أسعار Gemini API).
# الصوت بيتحسب 25 توكِن لكل ثانية، والمخرج ~175 توكِن لكل دقيقة.
DEFAULT_AUDIO_TOKENS_PER_SECOND = 25.0
DEFAULT_PRICE_AUDIO_PER_MTOK = 1.25
DEFAULT_PRICE_TEXT_PER_MTOK = 7.50
OUTPUT_TOKENS_PER_MINUTE = 175.0
PRICE_SOURCE = "https://ai.google.dev/gemini-api/docs/pricing"

# الصيغ اللي موديل التفريغ بيقبلها زي ما هي.
SUPPORTED_MIME = {
    ".wav": "audio/wav",
    ".mp3": "audio/mp3",
    ".mpeg": "audio/mpeg",
    ".mpga": "audio/mpeg",
    ".aiff": "audio/aiff",
    ".aif": "audio/aiff",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/opus",
    ".flac": "audio/flac",
    ".m4a": "audio/m4a",
    ".webm": "audio/webm",
}

# تلميح اللغة لموديل التفريغ (BCP-47). اللهجة المصرية أقرب حاجة للكلام اليومي.
LANGUAGE_HINTS = {
    "ar": "ar-EG",
    "ar-eg": "ar-EG",
    "ar_eg": "ar-EG",
    "en": "en-US",
    "en-us": "en-US",
}

NO_KEY_MESSAGE = (
    "مفيش مفتاح جوجل للتفريغ. حط GEMINI_API_KEY (أو GOOGLE_API_KEY) في .env، "
    "أو خلي STT_BACKEND=local لو مسطّب faster-whisper."
)


class SttError(RuntimeError):
    """فشل تفريغ بسبب معروف، ورسالته عربي مفهومة لصاحب الحساب."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message

    def __str__(self) -> str:  # noqa: D105
        return self.message


@dataclass
class AudioInfo:
    path: Path
    size: int
    mime: str
    seconds: float | None
    how: str = ""


@dataclass
class Cost:
    seconds: float
    audio_tokens: float
    text_tokens: float
    usd: float


@dataclass
class SttResult:
    text: str
    note: str
    seconds: float | None
    model: str
    chunks: int = 1
    usd: float = 0.0
    kind: str = "ok"
    cost: Cost | None = None


@dataclass
class Prepared:
    files: list[Path]
    mime: str
    note: str = ""
    cleanup: list[Path] = field(default_factory=list)


# ---------------- إعدادات مشتقة ----------------
def model_name(settings: Any) -> str:
    """اسم موديل التفريغ. فاضي = موديل التفريغ بتاع جوجل لو فيه مفتاح."""
    raw = (getattr(settings, "stt_model", "") or "").strip()
    if raw:
        return raw.split(":", 1)[1] if raw.startswith("google:") else raw
    if _google_key():
        return DEFAULT_MODEL
    return ""


def _google_key() -> str:
    return (
        (os.getenv("GEMINI_API_KEY") or "").strip()
        or (os.getenv("GOOGLE_API_KEY") or "").strip()
    )


def language_hints(language: str) -> list[str]:
    raw = (language or "").strip().lower()
    if not raw or raw == "auto":
        return []
    return [LANGUAGE_HINTS.get(raw, raw)]


def max_seconds(settings: Any) -> float:
    value = float(getattr(settings, "stt_max_seconds", 600.0) or 0)
    return value if value > 0 else 600.0


def chunk_seconds(settings: Any) -> float:
    value = float(getattr(settings, "stt_chunk_seconds", 300.0) or 0)
    return value if value > 0 else 300.0


def max_bytes(settings: Any) -> int:
    value = float(getattr(settings, "stt_max_mb", 14.0) or 0)
    if value <= 0:
        value = 14.0
    return int(min(value * 1024 * 1024, INLINE_MAX_BYTES))


def price_audio(settings: Any) -> float:
    value = float(getattr(settings, "stt_price_audio_per_mtok", 0.0) or 0)
    return value if value > 0 else DEFAULT_PRICE_AUDIO_PER_MTOK


def price_text(settings: Any) -> float:
    value = float(getattr(settings, "stt_price_text_per_mtok", 0.0) or 0)
    return value if value > 0 else DEFAULT_PRICE_TEXT_PER_MTOK


def tokens_per_second(settings: Any) -> float:
    value = float(getattr(settings, "stt_audio_tokens_per_second", 0.0) or 0)
    return value if value > 0 else DEFAULT_AUDIO_TOKENS_PER_SECOND


# ---------------- ffmpeg ----------------
def ffmpeg_bin(settings: Any) -> str | None:
    configured = (getattr(settings, "ffmpeg_path", "ffmpeg") or "ffmpeg").strip()
    return shutil.which(configured)


def ffprobe_bin(settings: Any) -> str | None:
    configured = Path((getattr(settings, "ffmpeg_path", "ffmpeg") or "ffmpeg").strip())
    sibling = configured.with_name(configured.stem + "probe" + configured.suffix)
    if configured.stem == "ffmpeg" and sibling.exists():
        return str(sibling)
    return shutil.which("ffprobe")


def _run(cmd: list[str], timeout: float = 300.0) -> tuple[bool, str]:
    """بيرجع (نجح، الناتج أو سبب الفشل)."""
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return False, "الأداة مش موجودة على الجهاز."
    except subprocess.TimeoutExpired:
        return False, "الأداة خدت وقت أطول من المسموح."
    except Exception as exc:  # noqa: BLE001
        return False, f"الأداة مشتغلتش: {type(exc).__name__}"
    if done.returncode != 0:
        tail = [line for line in (done.stderr or "").strip().splitlines() if line.strip()][-2:]
        return False, " ".join(tail) or f"خرج بكود {done.returncode}"
    return True, (done.stdout or "").strip()


# ---------------- القياس ----------------
def mime_for(path: Path) -> str | None:
    return SUPPORTED_MIME.get(Path(path).suffix.lower())


def duration_seconds(settings: Any, path: Path, mime: str | None = None) -> tuple[float | None, str]:
    """بيحاول يقيس الطول بـ ffprobe، وبعده رأس الـwav. مفيش تخمين."""
    probe = ffprobe_bin(settings)
    if probe:
        ok, out = _run(
            [
                probe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=nw=1:nk=1",
                str(path),
            ],
            timeout=30,
        )
        if ok and out:
            try:
                return float(out.splitlines()[0].strip()), "ffprobe"
            except ValueError:
                pass
    if (mime or mime_for(path)) == "audio/wav":
        try:
            with wave.open(str(path), "rb") as handle:
                rate = float(handle.getframerate() or 1)
                return handle.getnframes() / rate, "رأس wav"
        except Exception:  # noqa: BLE001
            pass
    return None, "مش قادر أقيس الطول"


def probe(settings: Any, path: Path) -> AudioInfo:
    path = Path(path)
    size = path.stat().st_size
    mime = mime_for(path)
    seconds, how = duration_seconds(settings, path, mime)
    return AudioInfo(path=path, size=size, mime=mime or "application/octet-stream", seconds=seconds, how=how)


# ---------------- التحويل والتقسيم ----------------
def _encode_mp3(settings: Any, src: Path, target: Path, bitrate: str = "64k") -> tuple[bool, str]:
    ffmpeg = ffmpeg_bin(settings)
    if not ffmpeg:
        return False, "ffmpeg مش موجود على الجهاز."
    base = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(src),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
    ]
    ok, note = _run([*base, "-c:a", "libmp3lame", "-b:a", bitrate, str(target)])
    if ok and target.exists() and target.stat().st_size > 0:
        return True, ""
    # بعض نسخ ffmpeg على ويندوز مافهاش libmp3lame: بنجرب المُرمِّز الأصلي.
    ok, second = _run([*base, "-c:a", "mp3", "-b:a", bitrate, str(target)])
    if ok and target.exists() and target.stat().st_size > 0:
        return True, ""
    return False, note or second


def split_mp3(settings: Any, src: Path, out_dir: Path, seconds: float) -> tuple[list[Path], str]:
    ffmpeg = ffmpeg_bin(settings)
    if not ffmpeg:
        return [], "ffmpeg مش موجود على الجهاز."
    out_dir.mkdir(parents=True, exist_ok=True)
    pattern = out_dir / "part-%03d.mp3"
    ok, note = _run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(src),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "64k",
            "-f",
            "segment",
            "-segment_time",
            str(int(max(1.0, seconds))),
            "-reset_timestamps",
            "1",
            str(pattern),
        ]
    )
    files = sorted(out_dir.glob("part-*.mp3"))
    if not ok and not files:
        return [], note
    return files, ""


def work_dir(settings: Any, path: Path) -> Path:
    base = Path(getattr(settings, "data_dir", ".")) / "voice" / "_stt"
    base.mkdir(parents=True, exist_ok=True)
    return base


def prepare(settings: Any, info: AudioInfo) -> Prepared:
    """بيجهّز الملفات اللي هتتبعت: تحويل لو الصيغة مش مقبولة، وتقسيم لو طويلة."""
    path = info.path
    limit_seconds = max_seconds(settings)
    chunk = chunk_seconds(settings)
    has_ffmpeg = ffmpeg_bin(settings) is not None
    out = work_dir(settings, path)
    cleanup: list[Path] = []

    if info.seconds is not None and info.seconds > MODEL_MAX_SECONDS:
        raise SttError(
            "too_long",
            f"التسجيل {info.seconds / 3600:.1f} ساعة، وسقف الموديل 8 ساعات في الطلب الواحد.",
        )

    if info.seconds is not None and info.seconds > limit_seconds:
        if not has_ffmpeg:
            raise SttError(
                "no_ffmpeg",
                f"التسجيل {info.seconds / 60:.1f} دقيقة، وأطول من السقف ({limit_seconds / 60:.0f} دقيقة). "
                "عشان أقسّمه محتاج ffmpeg على الجهاز.",
            )
        converted, why = _encode_mp3(settings, path, out / f"{path.stem}-full.mp3")
        if not converted:
            raise SttError("bad_format", f"مش قادر أجهّز التسجيل بـ ffmpeg: {why}")
        cleanup.append(out / f"{path.stem}-full.mp3")
        parts, why = split_mp3(settings, out / f"{path.stem}-full.mp3", out / f"{path.stem}-parts", chunk)
        if not parts:
            raise SttError("bad_format", f"مش قادر أقسّم التسجيل: {why}")
        cleanup.extend(parts)
        return Prepared(
            files=parts,
            mime="audio/mp3",
            note=f"اتقسم {len(parts)} أجزاء ({chunk / 60:.0f} دقيقة لكل جزء)",
            cleanup=cleanup,
        )

    if info.mime in SUPPORTED_MIME.values():
        if info.size <= max_bytes(settings):
            return Prepared(files=[path], mime=info.mime, note="")
        if not has_ffmpeg:
            raise SttError(
                "too_big",
                f"الملف {info.size // (1024 * 1024)} ميجا، وسقف الطلب 20 ميجا، "
                "ومحتاج ffmpeg عشان أضغطه.",
            )
        small, why = _encode_mp3(settings, path, out / f"{path.stem}-small.mp3", bitrate="32k")
        if not small:
            raise SttError("bad_format", f"مش قادر أضغط التسجيل بـ ffmpeg: {why}")
        target = out / f"{path.stem}-small.mp3"
        cleanup.append(target)
        if target.stat().st_size > max_bytes(settings):
            raise SttError(
                "too_big",
                f"الملف فضل {target.stat().st_size // (1024 * 1024)} ميجا بعد الضغط، وسقف الطلب 20 ميجا.",
            )
        return Prepared(files=[target], mime="audio/mp3", note="اتضغط عشان الحجم", cleanup=cleanup)

    # صيغة مش من صيغ الموديل (m4b، amr، wma، 3gp…)
    if not has_ffmpeg:
        raise SttError(
            "bad_format",
            f"صيغة {path.suffix or 'الملف'} مش من صيغ التفريغ، ومحتاج ffmpeg عشان أحوّلها.",
        )
    converted, why = _encode_mp3(settings, path, out / f"{path.stem}.mp3")
    if not converted:
        raise SttError("bad_format", f"مش قادر أحوّل {path.suffix or 'الملف'} بـ ffmpeg: {why}")
    target = out / f"{path.stem}.mp3"
    cleanup.append(target)
    if target.stat().st_size > max_bytes(settings):
        raise SttError(
            "too_big",
            f"الملف بعد التحويل {target.stat().st_size // (1024 * 1024)} ميجا، وسقف الطلب 20 ميجا.",
        )
    return Prepared(files=[target], mime="audio/mp3", note=f"اتحوّل من {path.suffix or 'صيغة تانية'}", cleanup=cleanup)


# ---------------- النداء نفسه ----------------
def _client(settings: Any):
    key = _google_key()
    if not key:
        raise SttError("no_key", NO_KEY_MESSAGE)
    try:
        from google import genai
    except Exception as exc:  # noqa: BLE001
        raise SttError(
            "no_sdk",
            f"مكتبة جوجل مش متسطبة ({type(exc).__name__}). سطّب requirements.txt.",
        ) from exc
    return genai.Client(api_key=key)


def _config(settings: Any, language: str):
    from google.genai import types

    hints = language_hints(language)
    config: dict[str, Any] = {"mode": "VERBATIM"}
    if hints:
        config["language_codes"] = hints
    return types.GenerateContentConfig(
        audio_transcription_config=types.AudioTranscriptionConfig(**config)
    )


def _text_of(response: Any) -> str:
    """بيجمع النص من أجزاء الرد: تفريغ صوتي لو موجود، وإلا نص عادي."""
    pieces: list[str] = []
    for part in list(getattr(response, "parts", None) or []):
        transcript = getattr(part, "audio_transcription", None)
        text = getattr(transcript, "text", None) if transcript is not None else None
        if not text:
            text = getattr(part, "text", None)
        if text and str(text).strip():
            pieces.append(str(text).strip())
    if pieces:
        return " ".join(pieces).strip()
    try:
        return str(getattr(response, "text", "") or "").strip()
    except Exception:  # noqa: BLE001 - بعض الردود مالهاش .text خالص
        return ""


def _one_call(client: Any, model: str, data: bytes, mime: str, config: Any) -> str:
    from google.genai import types

    response = client.models.generate_content(
        model=model,
        contents=[types.Part.from_bytes(data=data, mime_type=mime)],
        config=config,
    )
    return _text_of(response)


def classify(exc: Exception, model: str) -> SttError:
    """بيحوّل استثناء المزود لسبب معروف ورسالة عربي."""
    code = getattr(exc, "code", None)
    try:
        code = int(code) if code is not None else None
    except (TypeError, ValueError):
        code = None
    text = f"{type(exc).__name__}: {exc}".lower()

    if code in (401, 403) or "api key" in text or "unauthenticated" in text or "permission" in text:
        return SttError(
            "bad_key",
            "المفتاح مرفوض (401/403). اعمله rotate من aistudio.google.com/apikey "
            "وحط الجديد في .env باسم GEMINI_API_KEY.",
        )
    if code == 429 or "resource_exhausted" in text or "quota" in text or "rate limit" in text:
        return SttError(
            "quota",
            "الحصة خلصت أو الطلبات كتير (429). استنى شوية، أو خلي STT_BACKEND=local.",
        )
    if code == 404 or "not found" in text or "not_found" in text:
        return SttError(
            "model_unavailable",
            f"الموديل {model} مش متاح على المفتاح ده (404). غيّر STT_MODEL في .env.",
        )
    if code == 413 or "too large" in text or "payload" in text or "request size" in text:
        return SttError(
            "too_big",
            "المزود رفض حجم الملف (413). سقف الطلب 20 ميجا — قصّر التسجيل أو قسّمه.",
        )
    if code == 400 or "invalid_argument" in text:
        if "audio" in text or "mime" in text or "format" in text:
            return SttError(
                "bad_format",
                "المزود رفض صيغة الصوت (400). حوّله mp3 أو wav، واتأكد إن ffmpeg مسطّب.",
            )
        return SttError("rejected", f"المزود رفض الطلب: {str(exc)[:160]}")
    if isinstance(exc, (TimeoutError,)) or "timeout" in text or "deadline" in text:
        return SttError("network", "مش قادر أوصل للمزود في الوقت المسموح (مهلة). جرّب تاني.")
    if "connect" in text or "network" in text or "dns" in text or "ssl" in text:
        return SttError("network", "مفيش اتصال بالمزود. اتأكد من النت وجرّب تاني.")
    if code is not None and 500 <= code < 600:
        return SttError("network", f"المزود عنده مشكلة دلوقتي ({code}). جرّب بعد شوية.")
    return SttError("rejected", f"التفريغ فشل: {type(exc).__name__}: {str(exc)[:160]}")


# ---------------- التكلفة ----------------
def estimate_cost(settings: Any, seconds: float, text_chars: int = 0) -> Cost:
    audio_tokens = max(0.0, seconds) * tokens_per_second(settings)
    text_tokens = max(text_chars / 4.0, (max(0.0, seconds) / 60.0) * OUTPUT_TOKENS_PER_MINUTE)
    usd = (
        audio_tokens / 1_000_000.0 * price_audio(settings)
        + text_tokens / 1_000_000.0 * price_text(settings)
    )
    return Cost(seconds=seconds, audio_tokens=audio_tokens, text_tokens=text_tokens, usd=usd)


def price_per_minute(settings: Any) -> float:
    """سعر الدقيقة الواحدة تقديريًا (صوت داخل + نص خارج)."""
    return estimate_cost(settings, 60.0).usd


def format_cost(settings: Any, cost: Cost) -> str:
    return (
        f"{cost.seconds:.1f} ثانية · ~${cost.usd:.4f} "
        f"(≈${price_per_minute(settings):.4f}/دقيقة)"
    )


# ---------------- سجل الاستخدام ----------------
def usage_path(settings: Any) -> Path:
    return Path(getattr(settings, "data_dir", ".")) / "stt_usage.jsonl"


def record_usage(settings: Any, result: SttResult) -> None:
    """سطر واحد لكل تفريغ. الفشل هنا مايوقفش الرد."""
    try:
        path = usage_path(settings)
        path.parent.mkdir(parents=True, exist_ok=True)
        row = {
            "at": datetime.now().isoformat(timespec="seconds"),
            "model": result.model,
            "seconds": None if result.seconds is None else round(result.seconds, 2),
            "chunks": result.chunks,
            "usd": round(result.usd, 6),
            "kind": result.kind,
            "chars": len(result.text or ""),
        }
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 - السجل مش أهم من الرد
        pass


def usage_summary(settings: Any, days: int = 30) -> dict[str, Any]:
    path = usage_path(settings)
    since = datetime.now() - timedelta(days=max(1, int(days)))
    today = datetime.now().date().isoformat()
    rows: list[dict[str, Any]] = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            try:
                at = datetime.fromisoformat(str(row.get("at", "")))
            except ValueError:
                continue
            if at >= since:
                rows.append(row)
    total = sum(float(row.get("usd") or 0) for row in rows)
    today_total = sum(
        float(row.get("usd") or 0)
        for row in rows
        if str(row.get("at", "")).startswith(today)
    )
    seconds = sum(float(row.get("seconds") or 0) for row in rows)
    return {
        "calls": len(rows),
        "seconds": seconds,
        "usd": total,
        "today_usd": today_total,
        "per_minute": price_per_minute(settings),
        "days": max(1, int(days)),
        "path": str(path),
    }


def format_usage(settings: Any, days: int = 30) -> str:
    data = usage_summary(settings, days)
    if not data["calls"]:
        return f"مفيش تفريغ مسجّل في آخر {data['days']} يوم. السجل: {data['path']}"
    return (
        f"آخر {data['days']} يوم: {data['calls']} تفريغ، "
        f"{data['seconds'] / 60:.1f} دقيقة صوت، ~${data['usd']:.4f} "
        f"(النهارده ~${data['today_usd']:.4f}) · سعر الدقيقة ≈${data['per_minute']:.4f}\n"
        f"السجل: {data['path']}"
    )


# ---------------- الواجهة ----------------
def status(settings: Any) -> dict[str, Any]:
    model = model_name(settings)
    return {
        "ready": bool(model),
        "model": model,
        "key": bool(_google_key()),
        "ffmpeg": ffmpeg_bin(settings) is not None,
        "ffprobe": ffprobe_bin(settings) is not None,
        "max_seconds": max_seconds(settings),
        "chunk_seconds": chunk_seconds(settings),
        "max_mb": round(max_bytes(settings) / (1024 * 1024), 1),
        "per_minute": price_per_minute(settings),
        "price_source": PRICE_SOURCE,
    }


def transcribe(
    settings: Any,
    audio_path: Path | str,
    language: str = "",
) -> SttResult:
    """يفرّغ تسجيل بالمزود. بيرمي SttError بسبب معروف، وبيرجع نص فاضي لو مفيش كلام."""
    path = Path(audio_path)
    if not path.exists():
        raise SttError("missing", f"مفيش تسجيل بالمسار ده: {path}")
    if path.stat().st_size == 0:
        raise SttError("empty_file", "الملف فاضي (صفر بايت).")

    model = model_name(settings)
    if not model:
        raise SttError("no_key", NO_KEY_MESSAGE)

    info = probe(settings, path)
    if info.seconds is not None and info.seconds > MODEL_MAX_SECONDS:
        raise SttError(
            "too_long",
            f"التسجيل {info.seconds / 3600:.1f} ساعة، وسقف الموديل 8 ساعات في الطلب الواحد.",
        )

    prepared = prepare(settings, info)
    config = _config(settings, language)
    client = _client(settings)

    pieces: list[str] = []
    try:
        for part in prepared.files:
            data = part.read_bytes()
            try:
                pieces.append(_one_call(client, model, data, prepared.mime, config))
            except SttError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise classify(exc, model) from exc
    finally:
        for temp in prepared.cleanup:
            try:
                temp.unlink()
            except OSError:
                pass

    text = " ".join(piece for piece in pieces if piece).strip()
    seconds = info.seconds
    cost = estimate_cost(settings, seconds or 0.0, len(text))

    if not text:
        note = "مفيش كلام واضح في التسجيل"
        if seconds:
            note += f" ({seconds:.1f} ثانية)"
        if len(prepared.files) > 1:
            note += f"، اتفحص {len(prepared.files)} أجزاء"
        note += "."
        result = SttResult(
            text="",
            note=note,
            seconds=seconds,
            model=model,
            chunks=len(prepared.files),
            usd=cost.usd,
            kind="no_speech",
            cost=cost,
        )
        record_usage(settings, result)
        return result

    bits = [f"اتفرّغ بـ {model}"]
    if len(prepared.files) > 1:
        bits.append(f"{len(prepared.files)} أجزاء")
    if prepared.note:
        bits.append(prepared.note)
    bits.append(format_cost(settings, cost))
    result = SttResult(
        text=text,
        note=" · ".join(bits),
        seconds=seconds,
        model=model,
        chunks=len(prepared.files),
        usd=cost.usd,
        kind="ok",
        cost=cost,
    )
    record_usage(settings, result)
    return result
