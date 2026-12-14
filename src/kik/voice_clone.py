"""صوت صاحب الحساب: بروفايل من تسجيل قصير، ونطق شغله هو بصوته.

**النطاق مسموح:** فويس نوت يبعته هو، فيديو لشغله، تعليق صوتي على محتواه.
**ممنوع تمامًا:** إن كيك يتكلم بصوته مع طرف تالت في اجتماع أو مكالمة وهو
مش عارف. ده خداع للطرف التالت، والضرر بيرجع على صاحب الصوت مش على البرنامج.
بوت الاجتماع بيدخل، بيعلن نفسه، بياخد ملاحظات، وبيبعت تقرير — وبس.

الخصوصية: البروفايل (بصمة الصوت) بيفضل على جهازه. مفيش رفع لأي خدمة برّه
إلا لو صاحب الحساب فتح `ALLOW_CLOUD_VOICE=true` بنفسه. الافتراضي: محلي بس.

المحرك المحلي: XTTS (Coqui) أو أي محرك cloning محلي متسطب. لو مش موجود،
رسالة عربي واضحة — مفيش بديل سحابي صامت.
"""
from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

from .config import Settings

PROFILE_FILE = "voice_profile.json"
SAMPLE_SECONDS = 30
MIN_SAMPLE_SECONDS = 10


@dataclass
class VoiceProfile:
    name: str
    sample_path: str
    consent: bool
    created: str
    engine: str = "xtts"
    notes: str = ""


def profile_dir(settings: Settings) -> Path:
    folder = Path(settings.data_dir) / "voice_profile"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def profile_path(settings: Settings) -> Path:
    return profile_dir(settings) / PROFILE_FILE


def xtts_available() -> tuple[bool, str]:
    try:
        from TTS.api import TTS  # noqa: F401
    except Exception:  # noqa: BLE001
        return False, (
            "محرك الصوت المحلي مش متسطب. للتشغيل المحلي: pip install -r requirements-voice.txt "
            "(TTS/Coqui). الافتراضي إن الصوت مابيطلعش من الجهاز."
        )
    return True, "تمام"


def create_profile(
    settings: Settings,
    sample_path: str,
    name: str = "صاحب الحساب",
    consent: bool = False,
    seconds: float = 0.0,
) -> tuple[bool, str]:
    """بيسجل بروفايل صوت من تسجيله هو، بموافقة صريحة."""
    if not consent:
        return False, (
            "محتاج موافقة صريحة إن ده صوتك انت، وإن الاستخدام لشغلك انت بس. "
            "من غير الموافقة دي مفيش بروفايل."
        )
    source = Path(sample_path)
    if not source.exists():
        return False, f"مفيش تسجيل بالمسار ده: {sample_path}"
    if seconds and seconds < MIN_SAMPLE_SECONDS:
        return False, f"التسجيل قصير أوي ({int(seconds)} ثانية). عايز {MIN_SAMPLE_SECONDS}-{SAMPLE_SECONDS} ثانية."

    target = profile_dir(settings) / f"sample{source.suffix or '.wav'}"
    shutil.copy2(source, target)
    profile = VoiceProfile(
        name=name,
        sample_path=str(target),
        consent=True,
        created=date.today().isoformat(),
    )
    profile_path(settings).write_text(
        json.dumps(asdict(profile), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return True, (
        f"بروفايل الصوت اتسجل ({target.name}). بيفضل على جهازك، "
        "ومابيتبعتش لأي خدمة إلا لو انت فتحت ده بنفسك."
    )


def load_profile(settings: Settings) -> VoiceProfile | None:
    path = profile_path(settings)
    if not path.exists():
        return None
    try:
        return VoiceProfile(**json.loads(path.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, TypeError):
        return None


def speak(text: str, settings: Settings, out_path: Path | None = None) -> tuple[Path | None, str]:
    """بينطق النص بصوت صاحبه — لشغله هو بس."""
    profile = load_profile(settings)
    if profile is None:
        return None, "مفيش بروفايل صوت لسه. ابعتلي تسجيل 30 ثانية وأنا أبنيه."
    if not profile.consent:
        return None, "البروفايل من غير موافقة صريحة، مش هنطق بيه."

    ok, why = xtts_available()
    if not ok:
        return None, why

    target = Path(out_path) if out_path else profile_dir(settings) / f"out-{date.today().isoformat()}.wav"
    try:
        from TTS.api import TTS

        model = TTS(model_name="tts_models/multilingual/multi-dataset/xtts_v2", progress_bar=False)
        model.tts_to_file(text=text, speaker_wav=profile.sample_path, language="ar", file_path=str(target))
    except Exception as exc:  # noqa: BLE001
        return None, f"النطق فشل: {type(exc).__name__}"
    if not target.exists():
        return None, "المحرك مارجعش ملف صوت."
    return target, f"اتكلم بصوته واتحفظ في {target.name}"


def meeting_speak_refusal() -> str:
    """الرد الثابت لو حد طلب إن كيك يتكلم بصوته في اجتماع."""
    return (
        "مش هعمل ده. إني أتكلم بصوت صاحبي مع حد تاني في اجتماع أو مكالمة وهو مش عارف "
        "ده خداع للطرف التالت، والضرر بيرجع على صاحبي مش عليّ. "
        "اللي بوت الاجتماع بيعمله: يدخل، يعلن إنه بيسجل، ياخد ملاحظات، ويبعت تقرير."
    )


def profile_summary(settings: Settings) -> str:
    profile = load_profile(settings)
    if profile is None:
        return "مفيش بروفايل صوت. الصوت بيتبنى من تسجيل 10-30 ثانية بتسجيله هو."
    engine_ok, engine_note = xtts_available()
    return (
        f"بروفايل صوت: {profile.name} | اتسجل {profile.created}\n"
        f"المحرك المحلي: {'جاهز' if engine_ok else 'مش متسطب'}\n"
        f"الملف: {profile.sample_path} (على جهازك بس)\n"
        f"{'' if engine_ok else engine_note}"
    )
