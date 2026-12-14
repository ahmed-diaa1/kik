"""الصوت المحلي: Piper للكلام، كشف الكلام، والتقصير."""
from __future__ import annotations

import sys
import types
import wave
from array import array
from dataclasses import replace
from pathlib import Path

import pytest

from kik import audio_local


class FakeChunk:
    sample_rate = 16000

    def __init__(self, samples):
        self.audio_float_array = samples


class FakeVoice:
    loaded = 0

    def __init__(self):
        self.texts: list[str] = []

    @classmethod
    def load(cls, model_path, config_path=None):
        FakeVoice.loaded += 1
        return cls()

    def synthesize(self, text):
        self.texts.append(text)
        samples = [0.1, -0.1] * 4000  # نص ثانية على 16k
        return iter([FakeChunk(samples)])


@pytest.fixture(autouse=True)
def fake_piper(monkeypatch):
    module = types.ModuleType("piper_tts")
    module.PiperVoice = FakeVoice
    monkeypatch.setitem(sys.modules, "piper_tts", module)
    monkeypatch.setitem(sys.modules, "piper", module)
    audio_local.release()
    FakeVoice.loaded = 0
    yield
    audio_local.release()


@pytest.fixture
def voice_files(settings):
    onnx, config = audio_local.voice_paths(settings)
    onnx.write_bytes(b"fake-onnx")
    config.write_text("{}", encoding="utf-8")
    return onnx, config


def make_wav(path: Path, pattern: list[tuple[int, int]]) -> Path:
    """pattern: [(عيّنات، مدة بالثواني)] — بنبني wav فيه كلام وسكوت."""
    rate = 16000
    frames = array("h")
    for level, seconds in pattern:
        frames.extend([level] * int(rate * seconds))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(frames.tobytes())
    return path


def test_tts_available_with_fake_piper():
    ok, note = audio_local.tts_available()
    assert ok and "piper" in note


def test_tts_missing_library(monkeypatch):
    monkeypatch.setitem(sys.modules, "piper_tts", None)
    monkeypatch.setitem(sys.modules, "piper", None)
    ok, note = audio_local.tts_available()
    assert ok is False and "requirements-audio.txt" in note


def test_voice_not_downloaded_message(settings):
    ready, note = audio_local.voice_ready(settings)
    assert ready is False and "voice-download" in note


def test_synthesize_writes_wav(settings, voice_files, tmp_path):
    out = tmp_path / "speech.wav"
    path, note = audio_local.synthesize("أهلاً يا صاحب اللابتوب", out, settings)
    assert path is not None and path.exists()
    with wave.open(str(path)) as handle:
        assert handle.getframerate() == 16000
        assert handle.getnframes() > 1000
    assert "piper" in note


def test_synthesize_reuses_voice(settings, voice_files, tmp_path):
    audio_local.synthesize("جملة أولى", tmp_path / "a.wav", settings)
    audio_local.synthesize("جملة تانية", tmp_path / "b.wav", settings)
    assert FakeVoice.loaded == 1


def test_synthesize_without_voice_file(settings, tmp_path):
    path, note = audio_local.synthesize("كلام", tmp_path / "x.wav", settings)
    assert path is None and "voice-download" in note


def test_synthesize_empty_text(settings, voice_files, tmp_path):
    path, note = audio_local.synthesize("   ", tmp_path / "x.wav", settings)
    assert path is None and "مفيش نص" in note


def test_energy_vad_finds_speech(tmp_path):
    wav = make_wav(tmp_path / "mix.wav", [(8000, 0.6), (0, 0.8), (8000, 0.5)])
    segments = audio_local.energy_segments(wav)
    assert len(segments) == 2
    assert segments[0].start < 0.1 and segments[-1].end > 1.8


def test_energy_vad_silence_only(tmp_path):
    wav = make_wav(tmp_path / "silence.wav", [(0, 1.0)])
    assert audio_local.energy_segments(wav) == []


def test_speech_segments_reports_method(tmp_path):
    wav = make_wav(tmp_path / "mix.wav", [(8000, 0.5)])
    segments, how = audio_local.speech_segments(wav)
    assert segments and "طاقة" in how


def test_trim_silence(tmp_path):
    wav = make_wav(tmp_path / "mix.wav", [(0, 0.5), (8000, 0.6), (0, 0.5)])
    out = tmp_path / "trimmed.wav"
    path, note = audio_local.trim_silence(wav, out)
    assert path is not None and path.exists()
    with wave.open(str(path)) as handle:
        seconds = handle.getnframes() / handle.getframerate()
    assert seconds < 1.4


def test_trim_silence_without_speech(tmp_path):
    wav = make_wav(tmp_path / "silence.wav", [(0, 1.0)])
    path, note = audio_local.trim_silence(wav, tmp_path / "out.wav")
    assert path is None and "مفيش كلام" in note


def test_voice_backend_piper_used_by_voice_module(settings, voice_files, tmp_path):
    from kik.voice import synthesize

    active = replace(settings, voice_backend="piper", voice_replies=True)
    path, note = synthesize("تجربة صوت محلي", active, tmp_path)
    assert path is not None and path.suffix == ".wav"


def test_status_shape(settings):
    info = audio_local.status(settings)
    assert {"tts", "voice", "voice_ready", "diarization", "dir"} <= set(info)


def test_diarization_is_honest_about_models(settings):
    ok, note = audio_local.diarization_available()
    assert ok is False and ("موديل" in note or "sherpa" in note)
