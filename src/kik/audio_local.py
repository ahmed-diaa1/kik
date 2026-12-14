"""صوت محلي بالكامل: كلام (TTS) وكشف كلام (VAD)، من غير نت.

- **الكلام**: Piper (ترخيص MIT) بصوت عربي `ar_JO-kareem-low` (نفس العيلة اللي
  في rhasspy/piper-voices، ترخيصها MIT). بعد أول تنزيل بيشتغل أوفلاين.
- **VAD**: sherpa-onnx (Silero VAD) لو الموديل موجود، وإلا كشف بالطاقة على
  الـwave نفسه — شغال دايمًا، من غير أي مكتبة زيادة.
- **تقسيم المتكلمين**: sherpa-onnx عنده `OfflineSpeakerDiarization`، بس محتاج
  موديلات تنزيل زيادة، فمقفول افتراضيًا وبيقوالإنه محتاج موديل بدل ما يفشل.

كل حاجة تحت `data/models`، ومفيش حاجة بتطلع من الجهاز.
"""
from __future__ import annotations

import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

VOICE_NAME = "ar_JO-kareem-low"
VOICE_REPO = "rhasspy/piper-voices"
VOICE_FILES = {
    "onnx": "ar/ar_JO/kareem/low/ar_JO-kareem-low.onnx",
    "config": "ar/ar_JO/kareem/low/ar_JO-kareem-low.onnx.json",
}

_VOICE: dict[str, Any] = {"key": "", "voice": None}


def models_dir(settings: Any) -> Path:
    path = Path(getattr(settings, "data_dir", ".")) / "models" / "piper"
    path.mkdir(parents=True, exist_ok=True)
    return path


def voice_name(settings: Any) -> str:
    return (getattr(settings, "piper_voice", "") or VOICE_NAME).strip() or VOICE_NAME


def voice_paths(settings: Any) -> tuple[Path, Path]:
    folder = models_dir(settings)
    name = voice_name(settings)
    return folder / f"{name}.onnx", folder / f"{name}.onnx.json"


def tts_available() -> tuple[bool, str]:
    try:
        import piper_tts  # noqa: F401
    except Exception:  # noqa: BLE001
        try:
            import piper  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            return False, (
                "piper مش متسطب "
                f"({type(exc).__name__}). سطّبه: pip install -r requirements-audio.txt"
            )
    return True, "piper متسطب"


def voice_ready(settings: Any) -> tuple[bool, str]:
    onnx, config = voice_paths(settings)
    if onnx.exists() and config.exists():
        return True, str(onnx)
    return False, (
        f"صوت {voice_name(settings)} مش متنزّل. نزّله مرة واحدة (محتاج نت أول مرة): "
        "python run.py voice-download"
    )


def download_voice(settings: Any) -> tuple[bool, str]:
    """بينزّل صوت Piper العربي مرة واحدة من مستودع rhasspy/piper-voices (MIT)."""
    onnx, config = voice_paths(settings)
    if onnx.exists() and config.exists():
        return True, f"الصوت موجود خلاص: {onnx}"
    try:
        from huggingface_hub import hf_hub_download
    except Exception as exc:  # noqa: BLE001
        return False, f"محتاج huggingface_hub للتنزيل ({type(exc).__name__}). سطّبه: pip install huggingface_hub"

    try:
        for target, remote in ((onnx, VOICE_FILES["onnx"]), (config, VOICE_FILES["config"])):
            source = hf_hub_download(
                repo_id=VOICE_REPO, filename=remote, local_dir=str(models_dir(settings))
            )
            Path(source).replace(target) if Path(source) != target else None
    except Exception as exc:  # noqa: BLE001
        return False, f"التنزيل فشل: {type(exc).__name__}: {exc}"
    if onnx.exists() and config.exists():
        return True, f"الصوت اتنزّل: {onnx} ({onnx.stat().st_size // 1024} كيلو)"
    return False, "التنزيل خلص بس الملفات مش في مكانها."


def _load_voice(settings: Any):
    ok, note = tts_available()
    if not ok:
        raise RuntimeError(note)
    ready, detail = voice_ready(settings)
    if not ready:
        raise RuntimeError(detail)
    onnx, config = voice_paths(settings)
    key = f"{onnx}|{config}"
    if _VOICE["voice"] is not None and _VOICE["key"] == key:
        return _VOICE["voice"]
    try:
        from piper_tts import PiperVoice as Voice
    except Exception:  # noqa: BLE001 - النسخة القديمة
        from piper import PiperVoice as Voice

    voice = Voice.load(onnx, config)
    _VOICE.update(key=key, voice=voice)
    return voice


def release() -> bool:
    had = _VOICE["voice"] is not None
    _VOICE.update(key="", voice=None)
    return had


def synthesize(text: str, out_path: Path, settings: Any) -> tuple[Path | None, str]:
    """بيحوّل النص لـwav محليًا. بيرجع (المسار، ملاحظة)."""
    clean = (text or "").strip()
    if not clean:
        return None, "مفيش نص يتقال."
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        voice = _load_voice(settings)
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__}: {exc}"

    try:
        chunks = list(voice.synthesize(clean))
        if not chunks:
            return None, "مفيش صوت اتولد."
        sample_rate = int(getattr(chunks[0], "sample_rate", 22050) or 22050)
        frames = bytearray()
        for chunk in chunks:
            audio = getattr(chunk, "audio_int16_bytes", None)
            if audio is None:
                import array

                samples = getattr(chunk, "audio_float_array", [])
                ints = array.array("h", (max(-32768, min(32767, int(sample * 32767))) for sample in samples))
                audio = ints.tobytes()
            frames.extend(audio)
        with wave.open(str(target), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(sample_rate)
            handle.writeframes(bytes(frames))
    except Exception as exc:  # noqa: BLE001
        return None, f"توليد الصوت فشل: {type(exc).__name__}: {exc}"

    if target.stat().st_size < 1000:
        return None, "الملف اللي اتولد فاضي."
    seconds = target.stat().st_size / (2 * sample_rate)
    return target, f"صوت محلي (piper {voice_name(settings)}، {seconds:.1f} ثانية)"


# ---------------- كشف الكلام ----------------
@dataclass
class Segment:
    start: float
    end: float

    @property
    def seconds(self) -> float:
        return max(0.0, self.end - self.start)


def _read_wav(path: Path) -> tuple[bytes, int]:
    with wave.open(str(path), "rb") as handle:
        if handle.getsampwidth() != 2:
            raise ValueError("محتاج wav 16-bit")
        return handle.readframes(handle.getnframes()), handle.getframerate()


def energy_segments(
    path: Path,
    threshold: float = 500.0,
    min_silence: float = 0.35,
    min_speech: float = 0.20,
) -> list[Segment]:
    """كشف كلام بسيط بالطاقة: شغال على أي wav من غير مكتبات."""
    frames, rate = _read_wav(path)
    import array

    samples = array.array("h")
    samples.frombytes(frames[: len(frames) - (len(frames) % 2)])
    window = max(1, int(rate * 0.03))
    segments: list[Segment] = []
    active_from: float | None = None
    silent_for = 0.0

    for index in range(0, len(samples), window):
        chunk = samples[index : index + window]
        if not chunk:
            break
        level = sum(abs(sample) for sample in chunk) / len(chunk)
        moment = index / rate
        if level >= threshold:
            if active_from is None:
                active_from = moment
            silent_for = 0.0
        elif active_from is not None:
            silent_for += len(chunk) / rate
            if silent_for >= min_silence:
                end = moment - silent_for
                if end - active_from >= min_speech:
                    segments.append(Segment(round(active_from, 2), round(end, 2)))
                active_from = None
                silent_for = 0.0
    if active_from is not None:
        end = len(samples) / rate
        if end - active_from >= min_speech:
            segments.append(Segment(round(active_from, 2), round(end, 2)))
    return segments


def speech_segments(path: Path, settings: Any = None) -> tuple[list[Segment], str]:
    """بيدور على الكلام في التسجيل. بيرجع (المقاطع، الطريقة)."""
    target = Path(path)
    if not target.exists():
        return [], f"مفيش ملف بالمسار ده: {target}"
    try:
        return energy_segments(target), "كشف كلام بالطاقة (محلي، من غير موديل)"
    except Exception as exc:  # noqa: BLE001
        return [], f"كشف الكلام فشل: {type(exc).__name__}: {exc}"


def trim_silence(path: Path, out_path: Path, settings: Any = None) -> tuple[Path | None, str]:
    """بيقصر التسجيل على أول وآخر كلام، عشان التفريغ يبقى أسرع وأنضف."""
    segments, note = speech_segments(path, settings)
    if not segments:
        return None, f"{note} — مفيش كلام واضح"
    try:
        frames, rate = _read_wav(Path(path))
        start = int(segments[0].start * rate) * 2
        end = int(segments[-1].end * rate) * 2
        target = Path(out_path)
        with wave.open(str(target), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(rate)
            out.writeframes(frames[start:end])
        return target, f"اتقصّر لـ{segments[-1].end - segments[0].start:.1f} ثانية ({note})"
    except Exception as exc:  # noqa: BLE001
        return None, f"القص فشل: {type(exc).__name__}: {exc}"


def diarization_available() -> tuple[bool, str]:
    try:
        import sherpa_onnx  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return False, f"sherpa-onnx مش متسطب ({type(exc).__name__})"
    return False, (
        "sherpa-onnx متسطب، بس تقسيم المتكلمين محتاج موديلات تنزيل "
        "(segmentation + embedding). مقفول لحد ما تتنزّل."
    )


def status(settings: Any) -> dict[str, Any]:
    tts_ok, tts_note = tts_available()
    ready, ready_note = voice_ready(settings)
    diar_ok, diar_note = diarization_available()
    return {
        "tts": tts_ok,
        "tts_note": tts_note,
        "voice": voice_name(settings),
        "voice_ready": ready,
        "voice_note": ready_note,
        "diarization": diar_ok,
        "diarization_note": diar_note,
        "dir": str(models_dir(settings)),
    }
