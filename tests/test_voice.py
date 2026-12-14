from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from kik import voice as voice_mod


@pytest.fixture
def active(settings):
    return replace(settings, voice_replies=True)


def test_disabled_by_flag(settings):
    note, message = voice_mod.make_voice_note("أهلاً", settings)
    assert note is None and "مقفول" in message


def test_full_path_makes_ogg(active, monkeypatch):
    def fake_synth(text, out_path, voice):
        out_path.write_bytes(b"ID3fake-mp3")

    def fake_ffmpeg(ffmpeg, args, timeout=120.0):
        Path(args[-1]).write_bytes(b"OggSfake")
        return True, ""

    monkeypatch.setattr(voice_mod, "_synth_edge", fake_synth)
    monkeypatch.setattr(voice_mod, "_run_ffmpeg", fake_ffmpeg)

    note, message = voice_mod.make_voice_note("أهلاً يا صاحب الحساب", active)
    assert note is not None
    assert note.suffix == ".ogg"
    assert note.exists()
    assert message == "voice"


def test_falls_back_to_mp3_without_ffmpeg(active, monkeypatch):
    def fake_synth(text, out_path, voice):
        out_path.write_bytes(b"ID3fake-mp3")

    monkeypatch.setattr(voice_mod, "_synth_edge", fake_synth)
    monkeypatch.setattr(
        voice_mod, "_run_ffmpeg", lambda ffmpeg, args, timeout=120.0: (False, "ffmpeg مش موجود")
    )

    note, message = voice_mod.make_voice_note("أهلاً", active)
    assert note is not None and note.suffix == ".mp3"
    assert "mp3" in message


def test_backend_failure_is_reported(active, monkeypatch):
    def boom(text, out_path, voice):
        raise RuntimeError("مفيش نت")

    monkeypatch.setattr(voice_mod, "_synth_edge", boom)
    note, message = voice_mod.make_voice_note("أهلاً", active)
    assert note is None and "مفيش نت" in message


def test_unknown_backend(settings, monkeypatch):
    active = replace(settings, voice_replies=True, voice_backend="siri")
    note, message = voice_mod.make_voice_note("أهلاً", active)
    assert note is None and "مش معروف" in message


def test_long_text_is_truncated(active, monkeypatch):
    seen = {}

    def fake_synth(text, out_path, voice):
        seen["text"] = text
        out_path.write_bytes(b"ID3fake")

    monkeypatch.setattr(voice_mod, "_synth_edge", fake_synth)
    monkeypatch.setattr(
        voice_mod, "_run_ffmpeg", lambda ffmpeg, args, timeout=120.0: (False, "no ffmpeg")
    )

    long_text = "ا" * 5000
    voice_mod.make_voice_note(long_text, active)
    assert len(seen["text"]) <= voice_mod.VOICE_MAX_CHARS + 5


def test_empty_text(active):
    note, message = voice_mod.make_voice_note("   ", active)
    assert note is None and "مفيش نص" in message


def test_ffmpeg_available_check(settings):
    assert isinstance(voice_mod.ffmpeg_available(settings), bool)


def test_voice_backend_openai_requires_key(settings, monkeypatch):
    active = replace(settings, voice_replies=True, voice_backend="openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    note, message = voice_mod.make_voice_note("أهلاً", active)
    assert note is None and "OPENAI_API_KEY" in message
