"""تفريغ الصوت بالمزود: القياس، التحويل، التقسيم، الرفض، والتكلفة."""
from __future__ import annotations

import json
import shutil
import wave
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from kik import stt_cloud
from kik.stt_cloud import (
    AudioInfo,
    SttError,
    chunk_seconds,
    classify,
    estimate_cost,
    format_cost,
    format_usage,
    language_hints,
    max_bytes,
    max_seconds,
    mime_for,
    model_name,
    prepare,
    price_per_minute,
    probe,
    status,
    transcribe,
    usage_summary,
)

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def make_wav(path: Path, seconds: float = 2.0, rate: int = 8000) -> Path:
    frames = b"\x00\x00" * int(seconds * rate)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(frames)
    return path


class Boom(Exception):
    def __init__(self, code=None, message: str = "حصلت مشكلة"):
        super().__init__(message)
        self.code = code


class FakeClient:
    """بديل عميل المزود: بيسجل النداءات ويرجّع نص أو يرمي استثناء."""

    def __init__(self, texts: list[str] | None = None, exc: Exception | None = None):
        self.calls: list[dict] = []
        self._texts = list(texts or [])
        self._exc = exc
        self.models = self

    def generate_content(self, model, contents, config):  # noqa: ANN001
        self.calls.append({"model": model, "contents": contents, "config": config})
        if self._exc is not None:
            raise self._exc
        text = self._texts.pop(0) if self._texts else ""
        part = SimpleNamespace(
            text=None,
            audio_transcription=SimpleNamespace(text=text) if text else None,
        )
        return SimpleNamespace(parts=[part])


@pytest.fixture
def active(settings, tmp_path):
    """إعدادات بمفتاح جوجل ومجلد بيانات مؤقت."""
    return replace(settings, stt_model="gemini-transcribe-1")


# ---------------- الإعدادات المشتقة ----------------
def test_mime_for_known_and_unknown(tmp_path):
    assert mime_for(tmp_path / "a.ogg") == "audio/ogg"
    assert mime_for(tmp_path / "a.m4a") == "audio/m4a"
    assert mime_for(tmp_path / "a.wav") == "audio/wav"
    assert mime_for(tmp_path / "a.amr") is None


def test_language_hints_map_arabic_to_egyptian():
    assert language_hints("ar") == ["ar-EG"]
    assert language_hints("ar-eg") == ["ar-EG"]
    assert language_hints("en") == ["en-US"]


def test_language_hints_auto_is_empty():
    assert language_hints("auto") == []
    assert language_hints("") == []


def test_model_name_uses_setting_and_strips_provider_prefix(settings):
    assert model_name(replace(settings, stt_model="google:gemini-transcribe-1")) == (
        "gemini-transcribe-1"
    )


def test_model_name_empty_without_key(settings):
    assert model_name(settings) == ""


def test_model_name_defaults_to_transcribe_model_with_key(settings, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    assert model_name(settings) == stt_cloud.DEFAULT_MODEL


def test_limits_fall_back_to_defaults(settings):
    weird = replace(settings, stt_max_seconds=0, stt_chunk_seconds=0, stt_max_mb=0)
    assert max_seconds(weird) == 600
    assert chunk_seconds(weird) == 300
    assert max_bytes(weird) == 14 * 1024 * 1024


def test_max_bytes_never_exceeds_provider_ceiling(settings):
    assert max_bytes(replace(settings, stt_max_mb=500)) == stt_cloud.INLINE_MAX_BYTES


# ---------------- التكلفة ----------------
def test_cost_for_one_minute(active):
    cost = estimate_cost(active, 60.0)
    assert cost.audio_tokens == pytest.approx(1500.0)
    assert cost.usd == pytest.approx(0.0031875, rel=1e-3)


def test_price_per_minute_is_about_three_tenths_of_a_cent(active):
    assert price_per_minute(active) == pytest.approx(0.0032, abs=5e-5)


def test_cost_zero_seconds_is_zero(active):
    assert estimate_cost(active, 0.0).usd == 0.0


def test_cost_uses_actual_text_when_known(active):
    short = estimate_cost(active, 60.0, text_chars=40)
    long = estimate_cost(active, 60.0, text_chars=40_000)
    assert long.usd > short.usd


def test_format_cost_reads_like_a_receipt(active):
    line = format_cost(active, estimate_cost(active, 12.5))
    assert "12.5" in line and "~$" in line and "دقيقة" in line


# ---------------- القياس ----------------
def test_probe_reads_wav_duration(active, tmp_path):
    path = make_wav(tmp_path / "clip.wav", seconds=3.0)
    info = probe(active, path)
    assert info.mime == "audio/wav"
    assert info.seconds == pytest.approx(3.0, abs=0.1)
    assert info.size > 0


def test_probe_reports_unknown_duration_for_unsupported_file(active, tmp_path):
    path = tmp_path / "clip.weird"
    path.write_bytes(b"\x00" * 64)
    info = probe(active, path)
    assert info.mime == "application/octet-stream"
    assert info.seconds is None


# ---------------- التجهيز ----------------
def test_prepare_passes_supported_small_file_through(active, tmp_path):
    path = make_wav(tmp_path / "small.wav", seconds=1.0)
    prepared = prepare(active, probe(active, path))
    assert prepared.files == [path]
    assert prepared.mime == "audio/wav"
    assert prepared.cleanup == []


def test_prepare_without_ffmpeg_refuses_unknown_format(active, tmp_path, monkeypatch):
    monkeypatch.setattr(stt_cloud, "ffmpeg_bin", lambda settings: None)
    path = tmp_path / "voice.amr"
    path.write_bytes(b"\x00" * 128)
    with pytest.raises(SttError) as caught:
        prepare(active, probe(active, path))
    assert caught.value.kind == "bad_format"
    assert "ffmpeg" in caught.value.message


def test_prepare_without_ffmpeg_refuses_long_audio(active, tmp_path, monkeypatch):
    monkeypatch.setattr(stt_cloud, "ffmpeg_bin", lambda settings: None)
    path = make_wav(tmp_path / "long.wav", seconds=12.0)
    short = replace(active, stt_max_seconds=4)
    with pytest.raises(SttError) as caught:
        prepare(short, probe(short, path))
    assert caught.value.kind == "no_ffmpeg"
    assert "ffmpeg" in caught.value.message


def test_prepare_refuses_more_than_model_limit(active, tmp_path):
    path = make_wav(tmp_path / "tiny.wav", seconds=1.0)
    info = AudioInfo(
        path=path,
        size=path.stat().st_size,
        mime="audio/wav",
        seconds=9 * 3600.0,
        how="اختبار",
    )
    with pytest.raises(SttError) as caught:
        prepare(active, info)
    assert caught.value.kind == "too_long"


@pytest.mark.skipif(not HAS_FFMPEG, reason="محتاج ffmpeg")
def test_prepare_converts_unknown_format(active, tmp_path):
    source = make_wav(tmp_path / "recording.weird", seconds=1.0)
    prepared = prepare(active, probe(active, source))
    assert prepared.mime == "audio/mp3"
    assert prepared.files[0].suffix == ".mp3"
    assert prepared.files[0].exists()
    assert "اتحوّل" in prepared.note


@pytest.mark.skipif(not HAS_FFMPEG, reason="محتاج ffmpeg")
def test_prepare_splits_long_audio_into_chunks(active, tmp_path):
    source = make_wav(tmp_path / "long.wav", seconds=12.0)
    short = replace(active, stt_max_seconds=4, stt_chunk_seconds=4)
    prepared = prepare(short, probe(short, source))
    assert len(prepared.files) >= 2
    assert all(part.suffix == ".mp3" for part in prepared.files)
    assert "اتقسم" in prepared.note


def test_prepare_refuses_when_compressed_file_still_too_big(active, tmp_path):
    if not HAS_FFMPEG:
        pytest.skip("محتاج ffmpeg")
    source = make_wav(tmp_path / "big.wav", seconds=2.0)
    tiny = replace(active, stt_max_mb=0.0005)
    with pytest.raises(SttError) as caught:
        prepare(tiny, probe(tiny, source))
    assert caught.value.kind == "too_big"


# ---------------- تحويل رفض المزود ----------------
@pytest.mark.parametrize(
    "code,message,kind",
    [
        (401, "API key not valid", "bad_key"),
        (403, "permission denied", "bad_key"),
        (429, "RESOURCE_EXHAUSTED", "quota"),
        (404, "model not found", "model_unavailable"),
        (413, "request payload too large", "too_big"),
        (400, "invalid audio mime type", "bad_format"),
        (400, "bad request", "rejected"),
        (503, "service unavailable", "network"),
    ],
)
def test_classify_turns_provider_errors_into_known_reasons(code, message, kind):
    error = classify(Boom(code, message), "gemini-transcribe-1")
    assert error.kind == kind
    assert error.message.strip()


def test_classify_timeout_is_network():
    assert classify(TimeoutError("deadline exceeded"), "m").kind == "network"


# ---------------- النداء الكامل ----------------
def test_transcribe_returns_text_and_note(active, tmp_path, monkeypatch):
    path = make_wav(tmp_path / "clip.wav", seconds=2.0)
    client = FakeClient(["أهلاً يا هندسة"])
    monkeypatch.setattr(stt_cloud, "_client", lambda settings: client)

    result = transcribe(active, path, "ar")

    assert result.text == "أهلاً يا هندسة"
    assert result.kind == "ok"
    assert "gemini-transcribe-1" in result.note
    assert "~$" in result.note
    assert result.chunks == 1
    assert client.calls[0]["model"] == "gemini-transcribe-1"


def test_transcribe_sends_language_hint(active, tmp_path, monkeypatch):
    path = make_wav(tmp_path / "clip.wav", seconds=1.0)
    client = FakeClient(["تمام"])
    monkeypatch.setattr(stt_cloud, "_client", lambda settings: client)

    transcribe(active, path, "ar")

    config = client.calls[0]["config"]
    dumped = config.model_dump(exclude_none=True)
    assert dumped["audio_transcription_config"]["language_codes"] == ["ar-EG"]
    assert dumped["audio_transcription_config"]["mode"] == "VERBATIM"


@pytest.mark.skipif(not HAS_FFMPEG, reason="محتاج ffmpeg")
def test_transcribe_joins_chunks(active, tmp_path, monkeypatch):
    path = make_wav(tmp_path / "long.wav", seconds=12.0)
    client = FakeClient(["الجزء الأول", "الجزء التاني", "الجزء التالت"])
    monkeypatch.setattr(stt_cloud, "_client", lambda settings: client)

    short = replace(active, stt_max_seconds=4, stt_chunk_seconds=4)
    result = transcribe(short, path, "ar")

    assert len(client.calls) >= 2
    assert result.text.startswith("الجزء الأول")
    assert result.chunks == len(client.calls)


def test_transcribe_says_nothing_heard(active, tmp_path, monkeypatch):
    path = make_wav(tmp_path / "silence.wav", seconds=2.0)
    monkeypatch.setattr(stt_cloud, "_client", lambda settings: FakeClient([""]))

    result = transcribe(active, path, "ar")

    assert result.text == ""
    assert result.kind == "no_speech"
    assert "مفيش كلام واضح" in result.note


def test_transcribe_missing_file_raises(active, tmp_path):
    with pytest.raises(SttError) as caught:
        transcribe(active, tmp_path / "ghost.wav")
    assert caught.value.kind == "missing"


def test_transcribe_empty_file_raises(active, tmp_path):
    path = tmp_path / "empty.wav"
    path.write_bytes(b"")
    with pytest.raises(SttError) as caught:
        transcribe(active, path)
    assert caught.value.kind == "empty_file"


def test_transcribe_without_key_says_what_to_do(settings, tmp_path):
    path = make_wav(tmp_path / "clip.wav", seconds=1.0)
    with pytest.raises(SttError) as caught:
        transcribe(settings, path)
    assert caught.value.kind == "no_key"
    assert "GEMINI_API_KEY" in caught.value.message


def test_transcribe_turns_provider_rejection_into_reason(active, tmp_path, monkeypatch):
    path = make_wav(tmp_path / "clip.wav", seconds=1.0)
    monkeypatch.setattr(
        stt_cloud, "_client", lambda settings: FakeClient(exc=Boom(429, "RESOURCE_EXHAUSTED"))
    )
    with pytest.raises(SttError) as caught:
        transcribe(active, path)
    assert caught.value.kind == "quota"


# ---------------- قراءة الرد ----------------
def test_text_of_prefers_transcription_parts():
    response = SimpleNamespace(
        parts=[
            SimpleNamespace(text="نص عادي", audio_transcription=SimpleNamespace(text="الأول")),
            SimpleNamespace(text=None, audio_transcription=SimpleNamespace(text="التاني")),
        ]
    )
    assert stt_cloud._text_of(response) == "الأول التاني"


def test_text_of_falls_back_to_plain_text():
    response = SimpleNamespace(parts=[SimpleNamespace(text="كلام", audio_transcription=None)])
    assert stt_cloud._text_of(response) == "كلام"


def test_text_of_empty_response_is_empty():
    assert stt_cloud._text_of(SimpleNamespace(parts=[])) == ""


# ---------------- السجل ----------------
def test_usage_is_recorded_per_call(active, tmp_path, monkeypatch):
    path = make_wav(tmp_path / "clip.wav", seconds=2.0)
    monkeypatch.setattr(stt_cloud, "_client", lambda settings: FakeClient(["كلام"]))

    transcribe(active, path, "ar")
    transcribe(active, path, "ar")

    summary = usage_summary(active)
    assert summary["calls"] == 2
    assert summary["seconds"] == pytest.approx(4.0, abs=0.2)
    assert summary["usd"] > 0


def test_usage_file_is_json_lines(active, tmp_path, monkeypatch):
    path = make_wav(tmp_path / "clip.wav", seconds=1.0)
    monkeypatch.setattr(stt_cloud, "_client", lambda settings: FakeClient(["كلام"]))
    transcribe(active, path, "ar")

    rows = [
        json.loads(line)
        for line in stt_cloud.usage_path(active).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert rows and rows[0]["model"] == "gemini-transcribe-1"


def test_usage_summary_empty(settings):
    summary = usage_summary(settings)
    assert summary["calls"] == 0
    assert "مفيش تفريغ" in format_usage(settings)


def test_status_shows_limits_and_price(active):
    info = status(active)
    assert info["ready"] is True
    assert info["model"] == "gemini-transcribe-1"
    assert info["max_seconds"] == 600
    assert info["per_minute"] > 0


def test_status_without_key_is_not_ready(settings):
    assert status(settings)["ready"] is False


# ---------------- الترتيب في المحادثة الصوتية ----------------
def test_voice_chat_uses_provider_first(settings, tmp_path, monkeypatch):
    from kik import voice_chat

    path = make_wav(tmp_path / "clip.wav", seconds=1.0)

    def fake_cloud(settings_, audio_path, language=""):
        return stt_cloud.SttResult(
            text="نص من المزود",
            note="اتفرّغ بـ gemini-transcribe-1 · 1.0 ثانية · ~$0.0001",
            seconds=1.0,
            model="gemini-transcribe-1",
            usd=0.0001,
        )

    monkeypatch.setattr(stt_cloud, "transcribe", fake_cloud)
    text, note = voice_chat.transcribe(path, replace(settings, stt_backend="auto"))
    assert text == "نص من المزود"
    assert "gemini-transcribe-1" in note


def test_voice_chat_falls_back_to_local_when_no_key(settings, tmp_path, monkeypatch):
    from kik import voice_chat

    path = make_wav(tmp_path / "clip.wav", seconds=1.0)

    def no_key(settings_, audio_path, language=""):
        raise SttError("no_key", stt_cloud.NO_KEY_MESSAGE)

    monkeypatch.setattr(stt_cloud, "transcribe", no_key)
    monkeypatch.setattr(voice_chat, "_transcribe_local", lambda p, hint: (True, "نص محلي"))

    text, note = voice_chat.transcribe(path, replace(settings, stt_backend="auto"))
    assert text == "نص محلي"
    assert note == "اتفرّغ بـ local"


def test_voice_chat_stops_when_nothing_was_said(settings, tmp_path, monkeypatch):
    from kik import voice_chat

    path = make_wav(tmp_path / "clip.wav", seconds=1.0)
    tried: list[str] = []

    def silence(settings_, audio_path, language=""):
        return stt_cloud.SttResult(
            text="",
            note="مفيش كلام واضح في التسجيل (1.0 ثانية).",
            seconds=1.0,
            model="gemini-transcribe-1",
            kind="no_speech",
        )

    monkeypatch.setattr(stt_cloud, "transcribe", silence)
    monkeypatch.setattr(
        voice_chat, "_transcribe_local", lambda p, hint: tried.append("local") or (False, "لأ")
    )

    text, note = voice_chat.transcribe(path, replace(settings, stt_backend="auto"))
    assert text is None
    assert "مفيش كلام واضح" in note
    assert tried == []


def test_model_backend_refuses_stub_model(settings, tmp_path):
    """الموديل الوهمي مابيعرفش يسمع، فمايطلعش تفريغ وهمي بدل الحقيقة."""
    from kik import voice_chat

    path = make_wav(tmp_path / "clip.wav", seconds=1.0)
    ok, note = voice_chat._transcribe_with_model(path, replace(settings, model="stub"))
    assert ok is False
    assert "stub" in note


def test_voice_chat_explicit_provider_backend_only(settings, tmp_path, monkeypatch):
    from kik import voice_chat

    path = make_wav(tmp_path / "clip.wav", seconds=1.0)

    def no_key(settings_, audio_path, language=""):
        raise SttError("no_key", stt_cloud.NO_KEY_MESSAGE)

    monkeypatch.setattr(stt_cloud, "transcribe", no_key)
    monkeypatch.setattr(voice_chat, "_transcribe_local", lambda p, hint: (True, "نص محلي"))

    text, note = voice_chat.transcribe(path, replace(settings, stt_backend="provider"))
    assert text is None
    assert "GEMINI_API_KEY" in note
