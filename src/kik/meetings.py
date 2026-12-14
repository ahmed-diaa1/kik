"""الاجتماعات: كيك يدخل اجتماع، يعلن إنه بيسجل، يسجل، يفرّغ، ويكتب ملخص.

قاعدة ثابتة: الإعلان مش إعداد. لو الإعلان مشتغلش، البوت بيخرج ومابيسجلش.
الانضمام نفسه إجراء بيوصل لناس تانية، فبيتحتاج موافقة صاحب اللابتوب
(`/confirm`) قبل ما يحصل.

المنصات المدعومة في التصميم: Google Meet (الأول)، وZoom وTeams بنفس الواجهة
لو الطريق سمح. اللي بيحصل مع البوت على كل منصة مكتوب في README.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import Settings
from .db import new_id

ANNOUNCEMENT = (
    "أنا كيك، المساعد الشخصي لـ {owner}. الاجتماع ده بيتسجل ويتفرّغ على جهازه، "
    "والملخص بيروح له هو بس. لو حد مش موافق على التسجيل، قولولي وأنا أخرج حالًا."
)


def announcement_for(settings) -> str:
    """الإعلان باسم صاحب الحساب، مش باسم حد ثابت."""
    return ANNOUNCEMENT.format(owner=getattr(settings, "owner_name", "صاحب الحساب"))

PLATFORM_HOSTS = {
    "meet": ("meet.google.com",),
    "zoom": ("zoom.us", "zoom.com"),
    "teams": ("teams.microsoft.com", "teams.live.com"),
}

PLATFORM_LABELS = {"meet": "Google Meet", "zoom": "Zoom", "teams": "Microsoft Teams"}

# اللي بيحصل مع البوت على كل منصة (ملخص من توثيقهم، التفاصيل في README)
PLATFORM_NOTES = {
    "meet": (
        "Meet بيعامل البوت كأي مشارك. الدخول على طول أو استنى في غرفة الانتظار "
        "بيتحدد بإعدادات الاجتماع، وسياسة منظمة المضيف، وهل البوت داخل من حساب "
        "جوجل ولا ضيف. المضيف بس (أو من معاه صلاحية) اللي بيقدر يعدّيه."
    ),
    "zoom": (
        "Zoom عنده متطلبات رسمية على أدوات الاجتماعات الآلية: لازم إذن المضيف "
        "للتسجيل، والتطبيق لازم يلتزم بمتطلبات Zoom SDK ويطلّع إشعار للمشاركين. "
        "الاجتماع اللي فيه قفل أو تسجيل مقفول مش هيقبل التسجيل."
    ),
    "teams": (
        "Teams مش بيدخل أي حد من لينك لوحده: الانضمام البرمجي محتاج تطبيق "
        "مسجل في Entra ومصرح له، أو سياسة تسمح بالضيوف. من غير كده البوت "
        "هيوصل لصفحة الدخول وبيقف."
    ),
}


def detect_platform(url: str) -> str:
    body = (url or "").strip().lower()
    for platform, hosts in PLATFORM_HOSTS.items():
        if any(host in body for host in hosts):
            return platform
    return ""


def looks_like_meeting_url(url: str) -> bool:
    return bool(detect_platform(url)) and url.strip().startswith("http")


@dataclass
class MeetingRecord:
    id: str
    platform: str
    url: str
    status: str = "joined"  # joined | announced | recording | finished | failed | left
    started_at: str = ""
    ended_at: str = ""
    announcement_sent: bool = False
    participants: list[str] = field(default_factory=list)
    audio_path: str = ""
    transcript_path: str = ""
    report_path: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        return PLATFORM_LABELS.get(self.platform, self.platform)


class MeetingStore:
    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def _path(self, meeting_id: str) -> Path:
        return self.folder / f"{meeting_id}.json"

    def save(self, record: MeetingRecord) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self._path(record.id)
        path.write_text(
            json.dumps(asdict(record), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return path

    def load(self, meeting_id: str) -> MeetingRecord | None:
        path = self._path(meeting_id)
        if not path.exists():
            return None
        try:
            return MeetingRecord(**json.loads(path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, TypeError):
            return None

    def list(self, limit: int = 10) -> list[MeetingRecord]:
        if not self.folder.exists():
            return []
        records: list[MeetingRecord] = []
        for path in sorted(self.folder.glob("*.json"), reverse=True)[:limit]:
            record = self.load(path.stem)
            if record is not None:
                records.append(record)
        return records

    def last_open(self) -> MeetingRecord | None:
        for record in self.list(limit=20):
            if record.status in {"joined", "announced", "recording"}:
                return record
        return None


def format_status(record: MeetingRecord | None) -> str:
    if record is None:
        return "مفيش اجتماع شغال دلوقتي."
    lines = [
        f"اجتماع {record.label} — {record.id}",
        f"الحالة: {record.status} | بدأ: {record.started_at or '—'}",
        f"الإعلان: {'اتقال' if record.announcement_sent else 'لسه'}",
        f"مشاركين: {len(record.participants)}",
    ]
    if record.audio_path:
        lines.append(f"التسجيل: {record.audio_path}")
    if record.report_path:
        lines.append(f"الملخص: {record.report_path}")
    return "\n".join(lines)


class MeetingBot:
    """يدير اجتماع واحد في المرة: دخول، إعلان، تسجيل، خروج، تفريغ، ملخص."""

    def __init__(
        self,
        settings: Settings,
        backend: Any = None,
        recorder: Any = None,
        transcriber: Any = None,
    ):
        self.settings = settings
        self.store = MeetingStore(Path(settings.data_dir) / "meetings")
        self._backend = backend
        self._recorder = recorder
        self._transcriber = transcriber

    # ---------- الباك-إند والتسجيل ----------
    def backend(self):
        if self._backend is not None:
            return self._backend
        from .meeting_backends import BrowserMeetBackend

        return BrowserMeetBackend(self.settings)

    def recorder(self):
        if self._recorder is not None:
            return self._recorder
        from .audio_capture import LoopbackRecorder

        return LoopbackRecorder(self.settings)

    def transcriber(self):
        if self._transcriber is not None:
            return self._transcriber
        from .voice_chat import transcribe

        return transcribe

    # ---------- الدورة ----------
    def join(self, url: str, minutes: int = 60) -> tuple[bool, str]:
        clean = (url or "").strip()
        if not looks_like_meeting_url(clean):
            return False, (
                "اللينك ده مش لينك اجتماع أعرفه (Google Meet / Zoom / Teams). "
                "ابعت اللينك كامل."
            )

        platform = detect_platform(clean)
        backend = self.backend()
        ok, why = backend.available()
        if not ok:
            return False, why

        record = MeetingRecord(
            id=new_id("mtg"),
            platform=platform,
            url=clean,
            started_at=datetime.now().isoformat(timespec="seconds"),
        )

        joined, message = backend.join(clean, display_name="Kik")
        if not joined:
            record.status = "failed"
            record.notes.append(message)
            self.store.save(record)
            return False, f"مش قادر أدخل الاجتماع: {message}"

        announced, announce_message = backend.announce(announcement_for(self.settings))
        record.announcement_sent = announced
        if not announced:
            backend.leave()
            record.status = "left"
            record.notes.append(announce_message)
            self.store.save(record)
            return False, (
                "خرجت من الاجتماع: ماقدرتش أعلن إن الاجتماع بيتسجل "
                f"({announce_message}). الإعلان شرط، مش اختيار."
            )

        audio_path = Path(self.settings.data_dir) / "meetings" / f"{record.id}.wav"
        started, record_message = self.recorder().start(audio_path, minutes=minutes)
        if not started:
            backend.leave()
            record.status = "left"
            record.notes.append(record_message)
            self.store.save(record)
            return False, f"دخلت وأعلنت، بس التسجيل ماشتغلش: {record_message}"

        record.status = "recording"
        record.audio_path = str(audio_path)
        record.participants = list(getattr(backend, "participants", lambda: [])() or [])
        self.store.save(record)
        return True, (
            f"دخلت اجتماع {record.label} وقلت إني بأسجل. التسجيل شغال "
            f"({minutes} دقيقة كحد أقصى). رقم الاجتماع: {record.id}"
        )

    def stop(self) -> tuple[bool, str]:
        record = self.store.last_open()
        if record is None:
            return False, "مفيش اجتماع شغال."

        backend = self.backend()
        try:
            backend.leave()
        except Exception:  # noqa: BLE001
            pass
        ok, message = self.recorder().stop()
        record.status = "finished"
        record.ended_at = datetime.now().isoformat(timespec="seconds")
        self.store.save(record)
        return True, f"خرجت من الاجتماع. {message}"

    def status(self) -> str:
        return format_status(self.store.last_open())

    def finish(self, meeting_id: str = "") -> tuple[bool, str]:
        """يفرّغ التسجيل ويكتب ملخص. بيرجع (نجح، نص الملخص أو السبب)."""
        record = self.store.load(meeting_id) if meeting_id else self.store.last_open()
        if record is None:
            return False, "مفيش اجتماع بالرقم ده."

        audio = Path(record.audio_path) if record.audio_path else None
        if audio is None or not audio.exists():
            return False, "مفيش تسجيل محفوظ للاجتماع ده."

        from .meeting_report import build_report, transcribe_segments

        segments, note = transcribe_segments(audio, self.settings)
        if segments:
            text = "\n".join(
                f"[{int(row['start']) // 60:02d}:{int(row['start']) % 60:02d}] "
                f"{row['speaker']}: {row['text']}"
                for row in segments
            )
        else:
            text, note = self.transcriber()(audio, self.settings)
            if not text:
                return False, f"مش قادر أفرّغ التسجيل: {note}"

        transcript_path = audio.with_suffix(".txt")
        transcript_path.write_text(text, encoding="utf-8")
        report, report_path = build_report(self.settings, record, text, note, segments)
        record.transcript_path = str(transcript_path)
        record.report_path = str(report_path)
        record.status = "finished"
        self.store.save(record)
        return True, report

    def report_text(self, meeting_id: str = "") -> str:
        record = self.store.load(meeting_id) if meeting_id else self.store.last_open()
        if record is None or not record.report_path:
            return "مفيش ملخص محفوظ للاجتماع ده."
        try:
            return Path(record.report_path).read_text(encoding="utf-8")
        except OSError:
            return "ملف الملخص مش موجود."
