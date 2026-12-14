"""تسجيلات صاحب الحساب الحقيقية = مجموعة الاختبار، ومقارنة موديلات عليها.

الفكرة: بدل ما نختار موديل لهجة بالتخمين، بنسيب آخر كام تسجيل حقيقي (بحد
أقصى عشان الخصوصية والمساحة)، وأمر واحد يقارن موديلين على نفس التسجيلات
ويوريك النصين جنب بعض ونسبة التشابه. القرار يبقى بالدليل.

كل حاجة على الجهاز: التسجيلات في `data/voice/samples` وبتتقصّر لوحدها.
"""
from __future__ import annotations

import difflib
import json
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .embeddings import normalize_text

DEFAULT_KEEP = 8
META_SUFFIX = ".json"


def samples_dir(settings: Any) -> Path:
    path = Path(getattr(settings, "data_dir", ".")) / "voice" / "samples"
    path.mkdir(parents=True, exist_ok=True)
    return path


def keep_count(settings: Any) -> int:
    try:
        return max(0, int(getattr(settings, "stt_sample_keep", DEFAULT_KEEP)))
    except (TypeError, ValueError):
        return DEFAULT_KEEP


@dataclass
class Sample:
    audio: Path
    transcript: str
    note: str
    created: float

    @property
    def label(self) -> str:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(self.created))
        return f"{self.audio.stem} ({when})"


def keep_sample(
    settings: Any,
    audio_path: Path,
    transcript: str = "",
    note: str = "",
) -> Path | None:
    """بيحفظ التسجيل كعيّنة (لو الحد مش صفر)، وبيرجع المسار الجديد."""
    if keep_count(settings) == 0:
        return None
    source = Path(audio_path)
    if not source.exists():
        return None
    target_dir = samples_dir(settings)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    suffix = source.suffix or ".ogg"
    target = target_dir / f"sample-{stamp}{suffix}"
    counter = 1
    while target.exists():  # أكتر من تسجيل في نفس الثانية
        target = target_dir / f"sample-{stamp}-{counter}{suffix}"
        counter += 1
    try:
        shutil.copy2(source, target)
        target.with_suffix(target.suffix + META_SUFFIX).write_text(
            json.dumps(
                {"transcript": transcript, "note": note, "created": time.time()},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError:
        return None
    prune(settings)
    return target


def prune(settings: Any) -> int:
    """بيسيب آخر N عيّنة بس. بيرجع عدد اللي اتشال."""
    keep = keep_count(settings)
    folder = samples_dir(settings)
    audio_files = sorted(
        (path for path in folder.iterdir() if not path.name.endswith(META_SUFFIX)),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    removed = 0
    for old in audio_files[keep:]:
        for path in (old, old.with_suffix(old.suffix + META_SUFFIX)):
            try:
                path.unlink()
                removed += 1
            except OSError:
                pass
    return removed


def samples(settings: Any, limit: int | None = None) -> list[Sample]:
    folder = samples_dir(settings)
    rows: list[Sample] = []
    for path in sorted(
        (item for item in folder.iterdir() if not item.name.endswith(META_SUFFIX)),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    ):
        meta_path = path.with_suffix(path.suffix + META_SUFFIX)
        meta: dict[str, Any] = {}
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                meta = {}
        rows.append(
            Sample(
                audio=path,
                transcript=str(meta.get("transcript", "")),
                note=str(meta.get("note", "")),
                created=float(meta.get("created") or path.stat().st_mtime),
            )
        )
    return rows[:limit] if limit else rows


def format_samples(settings: Any) -> str:
    rows = samples(settings)
    if not rows:
        return (
            "مفيش تسجيلات محفوظة. ابعت فويس نوت (أو استخدم المحادثة الصوتية) "
            "وأنا أحفظ آخر كام واحد عشان نقارن عليهم."
        )
    lines = [f"آخر {len(rows)} تسجيل محفوظين للمقارنة:"]
    for row in rows:
        said = f" — «{row.transcript[:60]}»" if row.transcript else ""
        lines.append(f"- {row.label}{said}")
    return "\n".join(lines)


def _similarity(left: str, right: str) -> float:
    a = normalize_text(left)
    b = normalize_text(right)
    if not a and not b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def compare(
    settings: Any,
    models: list[str],
    limit: int = 5,
    language: str = "ar",
) -> str:
    """بيشغّل موديلين (أو أكتر) على نفس التسجيلات ويقارن النتايج."""
    from dataclasses import replace

    from . import stt_local

    picked = [model.strip() for model in models if model and model.strip()]
    if len(picked) < 2:
        return "محتاج موديلين على الأقل عشان المقارنة تبقى مفيدة."
    rows = samples(settings, limit=limit)
    if not rows:
        return format_samples(settings)

    results: dict[str, list[str]] = {model: [] for model in picked}
    for model in picked:
        stt_local.release()  # موديل واحد في الرام في نفس الوقت
        active = replace(settings, whisper_dialect_model=model, whisper_model=model)
        for row in rows:
            text, note = stt_local.transcribe_file(active, row.audio, language)
            results[model].append(text or f"(فشل: {note[:60]})")
    stt_local.release()

    baseline = picked[0]
    lines = [f"مقارنة {len(picked)} موديلات على {len(rows)} تسجيل حقيقي:"]
    for index, row in enumerate(rows):
        lines.append("")
        lines.append(f"■ {row.label}")
        for model in picked:
            text = results[model][index]
            mark = ""
            if model != baseline:
                mark = f"  (تشابه مع {baseline}: {_similarity(results[baseline][index], text) * 100:.0f}%)"
            lines.append(f"  [{model}] {text}{mark}")
    if row := rows[0] if rows else None:  # ملاحظة عن المرجع
        lines.append("")
        lines.append(
            "مفيش نص مرجعي مكتوب بإيد صاحبك، فالمقارنة بتوريك الفرق بين الموديلين "
            "وتشابههم. لو كتب التصحيح مرة، التصحيح بيتحفظ مع العيّنة ويبقى مرجع."
        )
    return "\n".join(lines)
