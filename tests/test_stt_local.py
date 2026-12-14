"""التفريغ المحلي: تحميل الموديل مرة واحدة، تفريغه بعد السكون، وأخطاء مفهومة."""
from __future__ import annotations

import sys
import types
from dataclasses import replace
from pathlib import Path

import pytest

from kik import stt_local


class FakeSegment:
    def __init__(self, start: float, end: float, text: str):
        self.start = start
        self.end = end
        self.text = text


class FakeInfo:
    language = "ar"


class FakeModel:
    instances = 0

    def __init__(self, name, device="cpu", compute_type="int8", download_root=""):
        FakeModel.instances += 1
        self.name = name
        self.device = device
        self.compute_type = compute_type
        self.download_root = download_root
        self.calls: list[dict] = []
        self.segments = [FakeSegment(0.0, 1.5, "امتحان الشبكات"), FakeSegment(1.5, 3.0, "يوم عشرين يونيو")]

    def transcribe(self, path, **kwargs):
        self.calls.append(kwargs)
        return iter(self.segments), FakeInfo()


@pytest.fixture(autouse=True)
def fake_whisper(monkeypatch):
    module = types.ModuleType("faster_whisper")
    module.WhisperModel = FakeModel
    ctranslate = types.ModuleType("ctranslate2")
    ctranslate.__version__ = "4.9.3"
    monkeypatch.setitem(sys.modules, "faster_whisper", module)
    monkeypatch.setitem(sys.modules, "ctranslate2", ctranslate)
    stt_local.release()
    FakeModel.instances = 0
    yield
    stt_local.release()


@pytest.fixture
def audio(tmp_path):
    path = tmp_path / "voice.wav"
    path.write_bytes(b"RIFF" + b"\x00" * 100)
    return path


def test_available_when_installed():
    ok, note = stt_local.available()
    assert ok and "faster-whisper" in note


def test_available_when_missing(monkeypatch):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    ok, note = stt_local.available()
    assert ok is False and "requirements-stt.txt" in note


def test_model_loads_once(settings, audio):
    stt_local.transcribe_file(settings, audio, "ar")
    stt_local.transcribe_file(settings, audio, "ar")
    assert FakeModel.instances == 1


def test_model_dir_inside_data(settings):
    assert stt_local.model_dir(settings).parent.parent == settings.data_dir


def test_release_frees_model(settings, audio):
    stt_local.transcribe_file(settings, audio, "ar")
    assert stt_local.status(settings)["loaded"] is True
    assert stt_local.release() is True
    assert stt_local.status(settings)["loaded"] is False
    assert stt_local.release() is False


def test_idle_release(settings, audio):
    stt_local.transcribe_file(settings, audio, "ar")
    stt_local._ENGINE["used_at"] = 0.0  # كأنه قاعد ساكت من زمان
    assert stt_local.release_if_idle(settings) is True


def test_idle_release_disabled(settings, audio):
    quiet = replace(settings, whisper_idle_unload_minutes=0)
    stt_local.transcribe_file(quiet, audio, "ar")
    stt_local._ENGINE["used_at"] = 0.0
    assert stt_local.release_if_idle(quiet) is False


def test_transcribe_returns_text(settings, audio):
    text, note = stt_local.transcribe_file(settings, audio, "ar")
    assert text == "امتحان الشبكات يوم عشرين يونيو"
    assert "faster-whisper" in note


def test_transcribe_passes_language_and_vad(settings, audio):
    stt_local.transcribe_file(settings, audio, "ar")
    model = stt_local._ENGINE["model"]
    assert model.calls[0]["language"] == "ar"
    assert model.calls[0]["vad_filter"] is True


def test_transcribe_auto_language_sends_none(settings, audio):
    stt_local.transcribe_file(settings, audio, "auto")
    model = stt_local._ENGINE["model"]
    assert model.calls[0]["language"] is None


def test_transcribe_missing_file(settings, tmp_path):
    text, note = stt_local.transcribe_file(settings, tmp_path / "nope.wav")
    assert text is None and "مفيش تسجيل" in note


def test_transcribe_silence(settings, audio):
    class Silent(FakeModel):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.segments = [FakeSegment(0.0, 1.0, "   ")]

    sys.modules["faster_whisper"].WhisperModel = Silent
    stt_local.release()
    text, note = stt_local.transcribe_file(settings, audio)
    assert text is None and "مفيش كلام" in note


def test_transcribe_error_is_reported(settings, audio):
    class Broken(FakeModel):
        def transcribe(self, path, **kwargs):
            raise RuntimeError("ctranslate2 وقع")

    sys.modules["faster_whisper"].WhisperModel = Broken
    stt_local.release()
    text, note = stt_local.transcribe_file(settings, audio)
    assert text is None and "التفريغ فشل" in note


def test_weak_laptop_uses_smaller_model(settings):
    assert stt_local.model_name(settings) == settings.whisper_model
    weak = replace(settings, weak_laptop=True)
    assert stt_local.model_name(weak) == weak.whisper_model_small


def test_segments_with_timestamps(settings, audio):
    rows, note = stt_local.transcribe_segments(settings, audio, "ar")
    assert len(rows) == 2 and rows[0]["start"] == 0.0
    text = stt_local.format_segments(rows)
    assert "[00:00]" in text and "امتحان" in text


def test_voice_chat_uses_local_engine(settings, audio, monkeypatch):
    from kik import voice_chat

    monkeypatch.setattr("kik.config.load_settings", lambda *a, **k: settings)
    ok, text = voice_chat._transcribe_local(audio, "ar")
    assert ok and "امتحان" in text


def test_offline_capabilities_report_transcription(settings):
    from kik.offline import capabilities

    rows = dict((name, ok) for name, ok, _ in capabilities(settings))
    assert rows["تفريغ الصوت"] is True
