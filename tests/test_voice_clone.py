"""اختبارات الصوت الشخصي: موافقة، بروفايل محلي، ورفض الكلام في الاجتماع."""
from __future__ import annotations

from pathlib import Path

from kik.voice_clone import (
    create_profile,
    load_profile,
    meeting_speak_refusal,
    profile_path,
    profile_summary,
    speak,
)


def _sample(tmp_path: Path) -> Path:
    path = tmp_path / "sample.wav"
    path.write_bytes(b"RIFF" + b"\x00" * 4000)
    return path


def test_profile_needs_consent(settings, tmp_path):
    ok, message = create_profile(settings, str(_sample(tmp_path)), consent=False)
    assert not ok and "موافقة" in message
    assert not profile_path(settings).exists()


def test_profile_short_sample_refused(settings, tmp_path):
    ok, message = create_profile(settings, str(_sample(tmp_path)), consent=True, seconds=3)
    assert not ok and "قصير" in message


def test_profile_created_locally(settings, tmp_path):
    ok, message = create_profile(settings, str(_sample(tmp_path)), consent=True, seconds=30)
    assert ok, message
    profile = load_profile(settings)
    assert profile is not None and profile.consent
    assert str(settings.data_dir) in profile.sample_path
    assert "على جهازك" in profile_summary(settings)


def test_speak_without_profile(settings):
    path, message = speak("أهلاً", settings)
    assert path is None and "مفيش بروفايل" in message


def test_speak_without_local_engine(settings, tmp_path, monkeypatch):
    create_profile(settings, str(_sample(tmp_path)), consent=True, seconds=30)
    monkeypatch.setattr("kik.voice_clone.xtts_available", lambda: (False, "المحرك مش متسطب"))
    path, message = speak("أهلاً", settings)
    assert path is None and "مش متسطب" in message


def test_meeting_speaking_is_refused():
    text = meeting_speak_refusal()
    assert "مش هعمل ده" in text
    assert "خداع" in text
    assert "يعلن" in text
