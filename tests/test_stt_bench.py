"""مجموعة اختبار من تسجيلات صاحب الحساب + مقارنة موديلات."""
from __future__ import annotations

import sys
import types
from dataclasses import replace
from pathlib import Path

import pytest

from kik import stt_bench, stt_local


class FakeSegment:
    def __init__(self, text: str, logprob: float = -0.2):
        self.start = 0.0
        self.end = 1.0
        self.text = text
        self.avg_logprob = logprob


class FakeInfo:
    language = "ar"


class FakeModel:
    def __init__(self, name, **kwargs):
        self.name = name

    def transcribe(self, path, **kwargs):
        # كل موديل بيرجع نص مختلف عشان نشوف الفرق في المقارنة
        text = "امتحان الشبكات يوم عشرين يونيو" if "small" in str(self.name) else "امتحان شبكات يوم 20 يونيو"
        return iter([FakeSegment(text)]), FakeInfo()


@pytest.fixture(autouse=True)
def fake_whisper(monkeypatch):
    module = types.ModuleType("faster_whisper")
    module.WhisperModel = FakeModel
    monkeypatch.setitem(sys.modules, "faster_whisper", module)
    monkeypatch.setitem(sys.modules, "ctranslate2", types.ModuleType("ctranslate2"))
    stt_local.release()
    yield
    stt_local.release()


def make_audio(folder: Path, name: str = "voice.ogg") -> Path:
    path = folder / name
    path.write_bytes(b"OggS" + b"\x00" * 40)
    return path


def test_keep_sample_copies_and_writes_meta(settings, tmp_path):
    audio = make_audio(tmp_path)
    kept = stt_bench.keep_sample(settings, audio, "نص التفريغ", "ملاحظة")
    assert kept is not None and kept.exists()
    rows = stt_bench.samples(settings)
    assert len(rows) == 1 and rows[0].transcript == "نص التفريغ"


def test_keep_sample_disabled(settings, tmp_path):
    quiet = replace(settings, stt_sample_keep=0)
    assert stt_bench.keep_sample(quiet, make_audio(tmp_path), "x") is None
    assert stt_bench.samples(quiet) == []


def test_prune_keeps_only_latest(settings, tmp_path):
    small = replace(settings, stt_sample_keep=2)
    for index in range(4):
        audio = make_audio(tmp_path, f"v{index}.ogg")
        stt_bench.keep_sample(small, audio, f"نص {index}")
    rows = stt_bench.samples(small)
    assert len(rows) == 2


def test_format_samples_empty(settings):
    assert "مفيش تسجيلات" in stt_bench.format_samples(settings)


def test_format_samples_lists(settings, tmp_path):
    stt_bench.keep_sample(settings, make_audio(tmp_path), "امتحان بكرة")
    text = stt_bench.format_samples(settings)
    assert "امتحان بكرة" in text


def test_compare_needs_two_models(settings):
    assert "موديلين" in stt_bench.compare(settings, ["small"])


def test_compare_without_samples(settings):
    assert "مفيش تسجيلات" in stt_bench.compare(settings, ["small", "base"])


def test_compare_shows_both_models(settings, tmp_path):
    stt_bench.keep_sample(settings, make_audio(tmp_path), "امتحان الشبكات")
    text = stt_bench.compare(settings, ["small", "medium"], limit=1)
    assert "[small]" in text and "[medium]" in text
    assert "تشابه" in text


def test_compare_releases_model_between_models(settings, tmp_path):
    stt_bench.keep_sample(settings, make_audio(tmp_path), "امتحان")
    stt_bench.compare(settings, ["small", "medium"], limit=1)
    assert stt_local.status(settings)["loaded"] is False


def test_similarity_ignores_normalization():
    assert stt_bench._similarity("الامتحان بكرة", "امتحان بكره") > 0.6


def test_cli_commands_registered(settings, capsys):
    from kik.cli import cmd_stt_samples

    assert cmd_stt_samples(settings) == 0
    assert "مفيش تسجيلات" in capsys.readouterr().out
