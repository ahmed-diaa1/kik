"""تفريغ الصوت محليًا بـ faster-whisper: من غير نت، ومن غير ما ياكل الرام.

قواعد مهمة:
- الموديل بيتحمّل مرة واحدة ويفضل في الرام، وبيتشال لوحده بعد فترة سكون
  (`WHISPER_IDLE_UNLOAD_MINUTES`)، عشان مايقعدش مزاحم الموديل المحلي.
- الملفات بتتحمّل في `data/models/whisper` (مش في مجلد المستخدم العام)،
  فالتفريغ بعد أول تنزيل شغال أوفلاين بالكامل.
- أي مشكلة (مكتبة مش متسطبة، موديل مش موجود، ملف تالف) بترجع رسالة مفهومة
  بدل ما ترمي استثناء في وش صاحب الحساب.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_MODEL = "small"
DEFAULT_COMPUTE = "int8"
DEFAULT_IDLE_MINUTES = 10

_ENGINE: dict[str, Any] = {"key": "", "model": None, "loaded_at": 0.0, "used_at": 0.0}


@dataclass
class Transcript:
    text: str
    language: str
    segments: list[dict[str, Any]]


def model_dir(settings: Any) -> Path:
    path = Path(getattr(settings, "data_dir", ".")) / "models" / "whisper"
    path.mkdir(parents=True, exist_ok=True)
    return path


def model_name(settings: Any) -> str:
    """موديل اللهجة (لو متظبط) بيغلب، وبعده موديل الجهاز العادي."""
    dialect = (getattr(settings, "whisper_dialect_model", "") or "").strip()
    if dialect:
        return dialect
    if getattr(settings, "weak_laptop", False):
        return getattr(settings, "whisper_model_small", "base") or "base"
    return getattr(settings, "whisper_model", DEFAULT_MODEL) or DEFAULT_MODEL


def available() -> tuple[bool, str]:
    try:
        import faster_whisper  # noqa: F401
        import ctranslate2  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return False, (
            "faster-whisper مش متسطب "
            f"({type(exc).__name__}). سطّبه: pip install -r requirements-stt.txt"
        )
    return True, "faster-whisper متسطب"


def load(settings: Any):
    """بيحمّل الموديل مرة واحدة ويرجّعه من الكاش بعد كده."""
    ok, note = available()
    if not ok:
        raise RuntimeError(note)
    from faster_whisper import WhisperModel

    name = model_name(settings)
    device = (getattr(settings, "whisper_device", "cpu") or "cpu").strip().lower()
    compute = (getattr(settings, "whisper_compute_type", DEFAULT_COMPUTE) or DEFAULT_COMPUTE).strip()
    key = f"{name}|{device}|{compute}"
    if _ENGINE["model"] is not None and _ENGINE["key"] == key:
        _ENGINE["used_at"] = time.time()
        return _ENGINE["model"]

    release()  # موديل تاني = نشيل القديم الأول
    model = WhisperModel(
        name,
        device=device,
        compute_type=compute,
        download_root=str(model_dir(settings)),
    )
    _ENGINE.update(key=key, model=model, loaded_at=time.time(), used_at=time.time())
    return model


def release() -> bool:
    """يفرّغ الموديل من الرام. بيرجع True لو كان فيه حاجة اتشالت."""
    had = _ENGINE["model"] is not None
    _ENGINE.update(model=None, key="", loaded_at=0.0, used_at=0.0)
    return had


def release_if_idle(settings: Any) -> bool:
    """بيتشال لوحده بعد فترة سكون (قاعدة: مش مع الموديل المحلي في نفس الوقت)."""
    minutes = float(getattr(settings, "whisper_idle_unload_minutes", DEFAULT_IDLE_MINUTES) or 0)
    if minutes <= 0 or _ENGINE["model"] is None:
        return False
    idle_seconds = time.time() - float(_ENGINE["used_at"] or 0)
    if idle_seconds >= minutes * 60:
        return release()
    return False


def status(settings: Any) -> dict[str, Any]:
    ok, note = available()
    loaded = _ENGINE["model"] is not None
    return {
        "available": ok,
        "note": note,
        "model": model_name(settings),
        "loaded": loaded,
        "idle_seconds": int(time.time() - float(_ENGINE["used_at"])) if loaded else 0,
        "dir": str(model_dir(settings)),
    }


def transcribe_file(
    settings: Any,
    audio_path: Path,
    language: str = "ar",
) -> tuple[str | None, str]:
    """يرجع (النص، ملاحظة). النص None لو مفيش كلام أو حصلت مشكلة."""
    path = Path(audio_path)
    if not path.exists():
        return None, f"مفيش تسجيل بالمسار ده: {path}"
    try:
        model = load(settings)
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__}: {exc}"

    hint = None if (language or "").strip().lower() in {"", "auto"} else language
    beam = int(getattr(settings, "whisper_beam_size", 1) or 1)
    try:
        segments, info = model.transcribe(
            str(path),
            language=hint,
            beam_size=max(1, min(beam, 5)),
            vad_filter=True,
            condition_on_previous_text=False,
        )
        collected = list(segments)
        pieces = [segment.text.strip() for segment in collected if segment.text.strip()]
        logs = [
            float(getattr(segment, "avg_logprob", 0.0) or 0.0)
            for segment in collected
            if segment.text.strip()
        ]
        avg_logprob = sum(logs) / len(logs) if logs else None
    except Exception as exc:  # noqa: BLE001
        return None, f"التفريغ فشل: {type(exc).__name__}: {exc}"

    _ENGINE["used_at"] = time.time()
    text = " ".join(pieces).strip()
    if not text:
        return None, "مفيش كلام واضح في التسجيل."
    detected = getattr(info, "language", hint or "")
    note = f"اتفرّغ محليًا (faster-whisper {model_name(settings)}، لغة: {detected or hint})"
    from .readback import low_confidence

    if low_confidence(avg_logprob):
        note += " | الثقة في التفريغ ضعيفة"
    return text, note


def transcribe_segments(
    settings: Any,
    audio_path: Path,
    language: str = "ar",
) -> tuple[list[dict[str, Any]], str]:
    """مقاطع بأوقاتها (للاجتماعات والفيديو)."""
    path = Path(audio_path)
    if not path.exists():
        return [], f"مفيش تسجيل بالمسار ده: {path}"
    try:
        model = load(settings)
    except Exception as exc:  # noqa: BLE001
        return [], f"{type(exc).__name__}: {exc}"

    hint = None if (language or "").strip().lower() in {"", "auto"} else language
    try:
        segments, _ = model.transcribe(
            str(path), language=hint, beam_size=1, vad_filter=True
        )
        rows = [
            {
                "start": round(float(segment.start), 2),
                "end": round(float(segment.end), 2),
                "text": segment.text.strip(),
            }
            for segment in segments
            if segment.text.strip()
        ]
    except Exception as exc:  # noqa: BLE001
        return [], f"التفريغ فشل: {type(exc).__name__}: {exc}"
    _ENGINE["used_at"] = time.time()
    return rows, f"اتفرّغ محليًا ({len(rows)} مقطع)"


def format_segments(rows: list[dict[str, Any]]) -> str:
    def stamp(seconds: float) -> str:
        total = int(seconds)
        return f"{total // 60:02d}:{total % 60:02d}"

    return "\n".join(f"[{stamp(row['start'])}] {row['text']}" for row in rows)
