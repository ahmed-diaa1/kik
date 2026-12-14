"""تفريغ الاجتماع بوقت ومتحدث، وملخص بيقول مين قال إيه والقرارات.

المتحدثين: faster-whisper بيدي المقاطع بوقتها من غير أسماء. الفصل بين
المتحدثين هنا **تقديري**: بنفصل لما يحصل سكوت أطول من ثانية ونص، وبنسميهم
"متكلم 1 / متكلم 2". ده مش diarization حقيقي. الحقيقي محتاج whisperx
وpyannote (موديل على Hugging Face بمفتاح) وده موثّق كخطوة اختيارية.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import Settings

GAP_SECONDS = 1.5
DECISION_WORDS = (
    "قرار",
    "قررنا",
    "اتفقنا",
    "هنعمل",
    "هيبقى",
    "الخلاصة",
    "decision",
    "agreed",
    "we will",
    "action item",
)


def _stamp(seconds: float) -> str:
    total = int(seconds or 0)
    return f"{total // 60:02d}:{total % 60:02d}"


def label_speakers(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """تقدير المتحدث بالسكوت: كل سكوت طويل = متحدث تاني."""
    current = 1
    previous_end = None
    for row in segments:
        if previous_end is not None and row["start"] - previous_end >= GAP_SECONDS:
            current = 2 if current == 1 else 1
        row["speaker"] = f"متكلم {current}"
        previous_end = row["end"]
    return segments


def transcribe_segments(audio: Path, settings: Settings) -> tuple[list[dict[str, Any]], str]:
    """مقاطع فيها (البداية، النهاية، النص، المتحدث التقديري)."""
    try:
        from faster_whisper import WhisperModel
    except Exception:  # noqa: BLE001
        return [], "faster-whisper مش متسطب"

    try:
        from .language import stt_language

        model = WhisperModel("small", device="auto", compute_type="int8")
        hint = stt_language(settings)
        segments, _ = model.transcribe(
            str(audio), language=None if hint in {"", "auto"} else hint
        )
        rows: list[dict[str, Any]] = [
            {
                "start": float(getattr(segment, "start", 0.0) or 0.0),
                "end": float(getattr(segment, "end", 0.0) or 0.0),
                "text": (getattr(segment, "text", "") or "").strip(),
            }
            for segment in segments
        ]
    except Exception as exc:  # noqa: BLE001
        return [], f"faster-whisper فشل: {type(exc).__name__}"

    return label_speakers([row for row in rows if row["text"]]), ""


def _decisions(segments: list[dict[str, Any]]) -> list[str]:
    found: list[str] = []
    for row in segments:
        text = row.get("text", "")
        if any(word in text.lower() for word in DECISION_WORDS):
            found.append(f"[{_stamp(row['start'])}] {row.get('speaker', '؟')}: {text}")
    return found


def build_report(
    settings: Settings,
    record: Any,
    text: str,
    note: str = "",
    segments: list[dict[str, Any]] | None = None,
) -> tuple[str, Path]:
    """يكتب ملخص Markdown ويرجعه مع مساره."""
    rows = segments or []
    speakers = sorted({row.get("speaker", "متكلم 1") for row in rows}) or ["متكلم 1"]
    attendees = list(getattr(record, "participants", []) or [])
    lines = [
        f"# ملخص اجتماع {getattr(record, 'label', '')}",
        "",
        f"- الوقت: {getattr(record, 'started_at', '')}",
        f"- اللينك: {getattr(record, 'url', '')}",
        f"- عدد الحضور: {len(attendees) if attendees else len(speakers)}"
        + (f" ({', '.join(attendees)})" if attendees else " (من التفريغ، تقديري)"),
        f"- الإعلان إن الاجتماع بيتسجل: "
        f"{'اتقال في أول الاجتماع' if getattr(record, 'announcement_sent', False) else 'مش متأكد'}",
        "",
        "## اللي اتقال (بوقته)",
    ]
    if rows:
        for row in rows:
            lines.append(
                f"- [{_stamp(row['start'])}] {row.get('speaker', '؟')}: {row['text']}"
            )
    else:
        lines.append(f"- [00:00] (تفريغ من غير وقت ولا فصل متحدثين)\n{text[:4000]}")

    decisions = _decisions(rows)
    lines += ["", "## القرارات"]
    lines += [f"- {item}" for item in decisions] or [
        "- مفيش قرار واضح في التفريغ. (ده مش معناه إن مفيش قرار، معناه إن مفيش جملة بتقول كده)"
    ]
    if note:
        lines += ["", f"> ملاحظة التفريغ: {note}"]
    lines += [
        "",
        "> المتحدثين هنا تقديري (فصل بالسكوت)، مش ببصمة صوت. "
        "للفصل الحقيقي: whisperx + pyannote بمفتاح Hugging Face.",
    ]

    body = "\n".join(lines)
    folder = Path(settings.data_dir) / "meetings"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{getattr(record, 'id', 'meeting')}-report.md"
    path.write_text(body + "\n", encoding="utf-8")
    return body, path
