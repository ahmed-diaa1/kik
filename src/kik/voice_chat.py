"""محادثة صوتية على اللابتوب: ميك + تفريغ + رد + صوت بيتشغّل.

مفيش مكالمة تليفون هنا: التسجيل من ميك الجهاز، والصوت بيطلع من السماعات.
كل حاجة بتقع بشكل نضيف لو المكتبة أو الجهاز مش موجود.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import wave
from datetime import datetime
from pathlib import Path

from .config import Settings
from .vision import VisionEngine

MAX_SECONDS = 60
DEFAULT_SECONDS = 6.0
SAMPLERATE = 16000

TRANSCRIBE_PROMPT = (
    "فرّغ الكلام اللي في التسجيل ده زي ما اتقال بالظبط، من غير تعليق ولا تلخيص. "
    "سيب كلمات اللهجة زي ما هي (عوز، كده، بقى، خلاص، تمام) وماتحوّلهاش لفصحى "
    "وماتصحّحش القواعد. لو الكلام إنجليزي اكتبه إنجليزي. "
    "لو مفيش كلام واضح، اكتب: (مفيش كلام واضح)."
)


class VoiceChatError(RuntimeError):
    pass


def mic_available() -> tuple[bool, str]:
    try:
        import sounddevice  # noqa: F401

        return True, "تمام"
    except Exception as exc:  # noqa: BLE001
        return False, (
            "مفيش مكتبة ميك متسطبة أو PortAudio مش موجود. "
            "شغّل: pip install -r requirements-vision.txt "
            f"({type(exc).__name__})"
        )


def speakers_available(settings: Settings) -> tuple[bool, str]:
    if shutil.which("ffplay") or shutil.which(settings.ffmpeg_path.replace("ffmpeg", "ffplay")):
        return True, "تمام"
    return False, "مفيش ffplay (بييجي مع ffmpeg) عشان أشغّل الصوت."


class Microphone:
    def __init__(self, out_dir: Path, samplerate: int = SAMPLERATE):
        self.out_dir = Path(out_dir)
        self.samplerate = samplerate

    def _path(self) -> Path:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        return self.out_dir / f"mic-{datetime.now().strftime('%Y%m%d-%H%M%S')}.wav"

    def record(self, seconds: float = DEFAULT_SECONDS) -> tuple[Path | None, str]:
        ok, why = mic_available()
        if not ok:
            return None, why
        seconds = max(0.5, min(float(seconds), MAX_SECONDS))

        import sounddevice as sd

        try:
            frames = sd.rec(
                int(seconds * self.samplerate),
                samplerate=self.samplerate,
                channels=1,
                dtype="int16",
            )
            sd.wait()
        except Exception as exc:  # noqa: BLE001
            return None, (
                "مش قادر أسجل من الميك. اتأكد إن ويندوز مدّي إذن الميكروفون "
                f"(Settings > Privacy > Microphone). ({type(exc).__name__})"
            )

        path = self._path()
        try:
            with wave.open(str(path), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(self.samplerate)
                handle.writeframes(frames.tobytes())
        except OSError as exc:
            return None, f"مش قادر أحفظ التسجيل: {exc}"
        return path, f"اتسجل {seconds:.0f} ثانية"


def _transcribe_local(audio_path: Path, language: str = "ar") -> tuple[bool, str]:
    from .config import load_settings
    from .stt_local import transcribe_file

    settings = load_settings()
    text, note = transcribe_file(settings, audio_path, language)
    if text:
        return True, text
    return False, note


def _transcribe_openai(audio_path: Path, language: str = "ar") -> tuple[bool, str]:
    import httpx

    key = (os.getenv("OPENAI_API_KEY") or "").strip()
    if not key:
        return False, "OPENAI_API_KEY ناقص"
    try:
        with audio_path.open("rb") as handle:
            response = httpx.post(
                "https://api.openai.com/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {key}"},
                files={"file": (audio_path.name, handle, "audio/wav")},
                data=(
                    {"model": "whisper-1", "language": language}
                    if language not in {"", "auto"}
                    else {"model": "whisper-1"}
                ),
                timeout=180.0,
            )
        response.raise_for_status()
        text = (response.json().get("text") or "").strip()
        return (bool(text), text or "مفيش كلام واضح")
    except Exception as exc:  # noqa: BLE001
        return False, f"whisper API فشل: {type(exc).__name__}"


def _transcribe_with_model(audio_path: Path, settings: Settings) -> tuple[bool, str]:
    engine = VisionEngine(settings)
    ok, why = engine.available()
    if not ok:
        return False, why
    from .providers import is_stub

    if is_stub(engine.model_name):
        # الموديل الوهمي بيرد أي كلام، ومش بيعرف يسمع. مانخليش تفريغ وهمي
        # يعدي على إنه تفريغ حقيقي.
        return False, "الموديل الوهمي (stub) مش بيسمع — حط مفتاح مزود أو STT_BACKEND=local"

    try:
        from pydantic_ai import Agent, BinaryContent

        media = "audio/wav" if audio_path.suffix.lower() == ".wav" else "audio/ogg"
        agent = Agent(
            engine._build(),  # noqa: SLF001 - نفس المحرك، استخدام داخلي
            instructions="انت بتفرّغ تسجيلات صوتية بدقة من غير تعليق.",
            name="kik-stt",
        )
        result = agent.run_sync(
            [TRANSCRIBE_PROMPT, BinaryContent(data=audio_path.read_bytes(), media_type=media)]
        )
        text = str(result.output).strip()
        return (bool(text), text or "مفيش كلام واضح")
    except Exception as exc:  # noqa: BLE001
        return False, f"الموديل مش قادر يسمع: {type(exc).__name__}"


def _transcribe_provider(
    audio_path: Path, settings: Settings, language: str = "ar"
) -> tuple[str | None, str, bool]:
    """تفريغ بالمزود اللي صاحب الحساب بيدفع له (Gemini Transcribe).

    بيرجع (النص، الملاحظة، خلاص). «خلاص» معناها إن مفيش فايدة نجرب مسار
    تاني: مفيش كلام في التسجيل، فمش هنرجع نجرّب whisper على نفس الملف.
    """
    from .stt_cloud import SttError, transcribe as transcribe_cloud

    try:
        result = transcribe_cloud(settings, audio_path, language)
    except SttError as exc:
        return None, exc.message, False
    except Exception as exc:  # noqa: BLE001 - أي حاجة تانية تتقال بالاسم
        return None, f"تفريغ المزود فشل: {type(exc).__name__}: {str(exc)[:160]}", False
    if not result.text:
        return None, result.note, True
    return result.text, result.note, False


def transcribe(audio_path: Path, settings: Settings) -> tuple[str | None, str]:
    """بيرجع (النص, ملاحظة عن الطريقة أو سبب الفشل)."""
    path = Path(audio_path)
    if not path.exists():
        return None, f"مفيش تسجيل بالمسار ده: {path}"

    backend = (settings.stt_backend or "auto").strip().lower()
    order = {
        "auto": ["provider", "local", "openai", "model"],
        "provider": ["provider"],
        "model": ["model"],
        "local": ["local"],
        "openai": ["openai"],
    }.get(backend, ["provider", "local", "openai", "model"])

    from .language import stt_language

    hint = stt_language(settings)
    notes: list[str] = []
    for name in order:
        if name == "provider":
            text, note, terminal = _transcribe_provider(path, settings, hint)
            if text:
                return text, note
            if terminal:
                return None, note
            notes.append(f"provider: {note}")
            continue
        if name == "local":
            ok, text = _transcribe_local(path, hint)
        elif name == "openai":
            ok, text = _transcribe_openai(path, hint)
        else:
            ok, text = _transcribe_with_model(path, settings)
        if ok:
            return text, f"اتفرّغ بـ {name}"
        notes.append(f"{name}: {text}")

    joined = " | ".join(notes)
    hint = ""
    if "GEMINI_API_KEY" not in joined and "OPENAI_API_KEY" not in joined:
        hint = " — حط GEMINI_API_KEY لموديل التفريغ، أو سطّب faster-whisper."
    return None, "مش قادر أفرّغ الصوت. " + joined + hint


def speak(text: str, settings: Settings) -> tuple[Path | None, str]:
    """بيحوّل الرد لصوت (نفس محرك الردود الصوتية)."""
    from dataclasses import replace

    from .voice import make_voice_note

    note, message = make_voice_note(text, replace(settings, voice_replies=True))
    if note is None:
        return None, message
    return note, message


def play(path: Path, settings: Settings) -> tuple[bool, str]:
    player = shutil.which("ffplay")
    if not player:
        candidate = Path(settings.ffmpeg_path).with_name("ffplay")
        player = str(candidate) if candidate.exists() else None
    if not player:
        return False, "مفيش ffplay عشان أشغّل الصوت على السماعات."
    try:
        subprocess.run(
            [player, "-nodisp", "-autoexit", "-loglevel", "quiet", str(path)],
            timeout=180,
            check=False,
        )
        return True, "اتشغّل"
    except Exception as exc:  # noqa: BLE001
        return False, f"مش قادر أشغّل الصوت: {type(exc).__name__}"
