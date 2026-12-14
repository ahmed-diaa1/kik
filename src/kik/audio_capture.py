"""تسجيل صوت الاجتماع من اللابتوب.

على ويندوز الطريقة الصح هي loopback: تسجل اللي بيتشغل على السماعات، يعني
صوت الاجتماع زي ما هو (مش صوت الأوضة من الميك). لو مكتبة loopback مش
موجودة، بنرجع للميك ونقول إن الجودة أقل.
"""
from __future__ import annotations

import threading
import wave
from pathlib import Path
from typing import Any

from .config import Settings

SAMPLERATE = 16000
CHANNELS = 1


def soundcard_available() -> tuple[bool, str]:
    try:
        import soundcard  # noqa: F401
    except Exception:  # noqa: BLE001
        return False, (
            "مفيش مكتبة تسجيل السماعات (soundcard). "
            "شغّل: pip install -r requirements-meetings.txt"
        )
    return True, "تمام"


def sounddevice_available() -> tuple[bool, str]:
    try:
        import sounddevice  # noqa: F401
    except Exception:  # noqa: BLE001
        return False, "مفيش مكتبة ميك (sounddevice) — pip install -r requirements-vision.txt"
    return True, "تمام"


class LoopbackRecorder:
    """بيسجل في ثريد ورا الكواليس لحد stop()."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._path: Path | None = None
        self._error = ""
        self.backend = ""

    def available(self) -> tuple[bool, str]:
        ok, _ = soundcard_available()
        if ok:
            return True, "loopback"
        ok, why = sounddevice_available()
        if ok:
            return True, "mic"
        return False, why

    def start(self, path: Path, minutes: int = 60) -> tuple[bool, str]:
        ok, why = self.available()
        if not ok:
            return False, why
        self.backend = why
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._record, args=(int(max(1, minutes)) * 60,), daemon=True
        )
        self._thread.start()
        note = "من السماعات (loopback)" if self.backend == "loopback" else "من الميك (جودة أقل)"
        return True, f"التسجيل شغال {note}"

    def _record(self, max_seconds: int) -> None:
        frames: list[bytes] = []
        try:
            if self.backend == "loopback":
                import soundcard as sc

                speaker = sc.default_speaker()
                mic = sc.get_microphone(id=str(speaker.name), include_loopback=True)
                with mic.recorder(samplerate=SAMPLERATE) as recorder:
                    while not self._stop.is_set() and len(frames) * 0.1 < max_seconds:
                        data = recorder.record(numframes=int(SAMPLERATE * 0.1))
                        frames.append(data.tobytes())
            else:
                import sounddevice as sd

                with sd.InputStream(samplerate=SAMPLERATE, channels=CHANNELS, dtype="int16") as stream:
                    while not self._stop.is_set() and len(frames) * 0.1 < max_seconds:
                        data, _ = stream.read(int(SAMPLERATE * 0.1))
                        frames.append(bytes(data))
        except Exception as exc:  # noqa: BLE001
            self._error = f"{type(exc).__name__}: {exc}"
            return

        if self._path is None:
            return
        try:
            with wave.open(str(self._path), "wb") as handle:
                handle.setnchannels(CHANNELS)
                handle.setsampwidth(2)
                handle.setframerate(SAMPLERATE)
                handle.writeframes(b"".join(frames))
        except OSError as exc:
            self._error = f"مش قادر أحفظ التسجيل: {exc}"

    def stop(self) -> tuple[bool, str]:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
            self._thread = None
        if self._error:
            return False, f"التسجيل وقف بمشكلة: {self._error}"
        if self._path is None or not self._path.exists():
            return False, "مفيش ملف تسجيل اتحفظ."
        size = self._path.stat().st_size
        if size < 2000:
            return False, "التسجيل طلع فاضي تقريبًا (مفيش صوت اتسجل)."
        return True, f"التسجيل اتحفظ ({size // 1024} كيلوبايت)."


class FakeRecorder:
    """مسجل وهمي للتجربة والاختبارات: بيكتب wav صغير صالح."""

    def __init__(self, fail: bool = False):
        self.fail = fail
        self.started = False
        self.stopped = False

    def available(self) -> tuple[bool, str]:
        return True, "loopback"

    def start(self, path: Path, minutes: int = 60) -> tuple[bool, str]:
        if self.fail:
            return False, "التسجيل ماشتغلش (تجربة)"
        self.started = True
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as handle:
            handle.setnchannels(CHANNELS)
            handle.setsampwidth(2)
            handle.setframerate(SAMPLERATE)
            handle.writeframes(b"\x00\x01" * 4000)
        return True, "التسجيل شغال (وهمي)"

    def stop(self) -> tuple[bool, str]:
        self.stopped = True
        return True, "التسجيل اتحفظ (وهمي)."
