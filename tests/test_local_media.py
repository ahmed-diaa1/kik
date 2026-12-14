"""اختبارات الحاجات المحلية: كاميرا، رؤية، ميك، تعديل صور، فيديو.

كلها من غير هاردوير ومن غير مفاتيح: يا نسخة وهمية، يا موديول مزيف، يا ffmpeg
الحقيقي لو موجود على الجهاز.
"""
from __future__ import annotations

import sys
import types
from dataclasses import replace
from pathlib import Path

import pytest

from kik import camera as camera_mod
from kik import image_edit as image_mod
from kik import video as video_mod
from kik import voice_chat as voice_mod
from kik.camera import Camera
from kik.image_edit import edit_ai, edit_local
from kik.stubs import StubCamera, StubGoogle, StubImages, StubVision
from kik.video import make_video, render_text_slide, video_from_prompt
from kik.vision import VisionEngine
from kik.voice_chat import Microphone, mic_available, play, transcribe

Image = pytest.importorskip("PIL.Image")


def _png(path: Path, size=(120, 80)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (200, 30, 30)).save(path)
    return path


# ----------------------------- الرؤية -----------------------------


def test_vision_missing_file(settings):
    ok, message = VisionEngine(settings).ask(Path("/tmp/مفيش-صورة-كده.png"))
    assert not ok
    assert "مفيش صورة" in message


def test_vision_empty_and_oversized_file(settings, tmp_path):
    empty = tmp_path / "empty.png"
    empty.write_bytes(b"")
    ok, message = VisionEngine(settings).ask(empty)
    assert not ok and "فاضية" in message

    big = tmp_path / "big.png"
    with big.open("wb") as handle:
        handle.truncate(13 * 1024 * 1024)
    ok, message = VisionEngine(settings).ask(big)
    assert not ok and "كبيرة" in message


def test_vision_without_key_says_which_key(settings, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    active = replace(settings, vision_model="openai:gpt-4o")
    engine = VisionEngine(active)
    ok, why = engine.available()
    assert not ok
    assert "OPENAI_API_KEY" in why or "مفتاح" in why


def test_vision_answers_with_a_model(settings, tmp_path):
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    def answer(messages, info):
        return ModelResponse(parts=[TextPart("شايف كوباية على الترابيزة.")])

    active = replace(settings, vision_model="stub")
    image = _png(tmp_path / "صورة.png")
    ok, text = VisionEngine(active, model=FunctionModel(answer)).ask(image, "ايه ده؟")
    assert ok, text
    assert "كوباية" in text


def test_vision_sends_the_image_bytes(settings, tmp_path):
    """التأكيد إن الصورة نفسها بتوصل للموديل كـ BinaryContent."""
    from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    seen: list[str] = []

    def answer(messages, info):
        for message in messages:
            if isinstance(message, ModelRequest):
                for part in message.parts:
                    content = getattr(part, "content", part)
                    if isinstance(content, list):
                        seen.extend(type(item).__name__ for item in content)
                    else:
                        seen.append(type(part).__name__)
        return ModelResponse(parts=[TextPart("تمام")])

    active = replace(settings, vision_model="stub")
    image = _png(tmp_path / "img.png")
    VisionEngine(active, model=FunctionModel(answer)).ask(image)
    assert "BinaryContent" in seen


# ----------------------------- الكاميرا -----------------------------


def test_camera_without_opencv(settings, monkeypatch):
    monkeypatch.setattr(camera_mod, "cv2_available", lambda: False)
    ok, why = Camera(0, Path("/tmp")).available()
    assert not ok and "pip install" in why
    path, message = Camera(0, Path("/tmp")).capture()
    assert path is None and "pip install" in message


def _fake_cv2(opened: bool = True):
    module = types.ModuleType("cv2")

    class Capture:
        def __init__(self, index):
            self.index = index

        def isOpened(self):  # noqa: N802 - نفس اسم opencv
            return opened

        def read(self):
            return True, "frame"

        def release(self):
            return None

    module.VideoCapture = Capture
    module.imwrite = lambda path, frame: Path(path).write_bytes(b"fake-jpeg") or True
    return module


def test_camera_capture_writes_a_file(settings, tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "cv2", _fake_cv2(True))
    monkeypatch.setattr(camera_mod, "cv2_available", lambda: True)
    path, message = Camera(0, tmp_path / "cam").capture()
    assert path is not None, message
    assert Path(path).exists()


def test_camera_busy_or_denied_explains_privacy(settings, tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "cv2", _fake_cv2(False))
    monkeypatch.setattr(camera_mod, "cv2_available", lambda: True)
    path, message = Camera(0, tmp_path / "cam").capture()
    assert path is None
    assert "Settings > Privacy > Camera" in message


# ----------------------------- الميك والتفريغ -----------------------------


def test_mic_without_library(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", None)
    ok, why = mic_available()
    assert not ok and "pip install" in why


def test_record_without_mic(settings, tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", None)
    path, message = Microphone(tmp_path).record(1)
    assert path is None and "pip install" in message


def test_record_with_fake_mic(tmp_path, monkeypatch):
    module = types.ModuleType("sounddevice")

    class Frames:
        def tobytes(self):
            return b"\x00\x01" * 800

    module.rec = lambda *a, **k: Frames()
    module.wait = lambda: None
    monkeypatch.setitem(sys.modules, "sounddevice", module)
    monkeypatch.setattr(voice_mod, "mic_available", lambda: (True, "تمام"))

    path, message = Microphone(tmp_path).record(1)
    assert path is not None, message
    assert path.exists() and path.suffix == ".wav"
    import wave

    with wave.open(str(path), "rb") as handle:
        assert handle.getnchannels() == 1


def test_transcribe_missing_file(settings, tmp_path):
    text, note = transcribe(tmp_path / "مفيش.wav", settings)
    assert text is None and "مفيش تسجيل" in note


def test_transcribe_falls_through_backends(settings, tmp_path, monkeypatch):
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"RIFF")
    monkeypatch.setattr(voice_mod, "_transcribe_local", lambda *a: (False, "مش متسطب"))
    monkeypatch.setattr(voice_mod, "_transcribe_openai", lambda *a: (True, "ازيك يا كيك"))
    text, note = transcribe(audio, settings)
    assert text == "ازيك يا كيك"
    assert "openai" in note


def test_transcribe_pinned_local_reports_why(settings, tmp_path, monkeypatch):
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"RIFF")
    monkeypatch.setattr(voice_mod, "_transcribe_local", lambda *a: (False, "faster-whisper مش متسطب"))
    text, note = transcribe(audio, replace(settings, stt_backend="local"))
    assert text is None
    assert "faster-whisper" in note


def test_play_without_ffplay(settings, monkeypatch):
    monkeypatch.setattr(voice_mod.shutil, "which", lambda name: None)
    ok, message = play(Path("/tmp/x.wav"), replace(settings, ffmpeg_path="/tmp/مفيش-ffmpeg"))
    assert not ok and "ffplay" in message


# ----------------------------- تعديل الصور -----------------------------


def test_local_ops(tmp_path):
    source = _png(tmp_path / "in.png")
    ok, message = edit_local(source, tmp_path / "small.png", "resize", width=60)
    assert ok, message
    assert Image.open(tmp_path / "small.png").width == 60

    ok, _ = edit_local(source, tmp_path / "crop.png", "crop", width=40, height=40)
    assert ok and Image.open(tmp_path / "crop.png").size == (40, 40)

    for op in ("rotate", "grayscale", "blur", "sharpen", "flip"):
        ok, message = edit_local(source, tmp_path / f"{op}.png", op)
        assert ok, f"{op}: {message}"

    ok, message = edit_local(source, tmp_path / "text.png", "text", text="كيك")
    assert ok, message


def test_local_op_needs_arguments(tmp_path):
    source = _png(tmp_path / "in.png")
    ok, message = edit_local(source, tmp_path / "x.png", "resize")
    assert not ok and "width" in message
    ok, message = edit_local(source, tmp_path / "x.png", "قص")
    assert not ok and "مش معروفة" in message
    ok, message = edit_local(source, tmp_path / "x.png", "text")
    assert not ok and "النص" in message


def test_edit_ai_needs_a_model(settings, tmp_path):
    source = _png(tmp_path / "in.png")
    ok, message = edit_ai("خليها أبيض وأسود", source, tmp_path / "out.png", settings)
    assert not ok and "IMAGE_MODEL" in message


def test_edit_ai_openai(settings, tmp_path, monkeypatch):
    import base64

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    captured = {}

    def fake_post(url, headers, files, data, timeout=180.0):
        captured["url"] = url
        captured["data"] = data
        return {"data": [{"b64_json": base64.b64encode(b"\x89PNG\r\n\x1a\n-edited").decode()}]}

    monkeypatch.setattr(image_mod, "_post_multipart", fake_post)
    source = _png(tmp_path / "in.png")
    active = replace(settings, image_model="openai:gpt-image-1")
    ok, message = edit_ai("حولها لكارتون", source, tmp_path / "out.png", active)
    assert ok, message
    assert captured["url"].endswith("/images/edits")
    assert captured["data"]["prompt"] == "حولها لكارتون"
    assert (tmp_path / "out.png").exists()


# ----------------------------- الفيديو -----------------------------


def test_render_text_slide(settings, tmp_path):
    ok, message = render_text_slide("", tmp_path / "s.png")
    assert not ok and "مفيش نص" in message

    png, message = render_text_slide("Kik demo", tmp_path / "s.png", size=(320, 180))
    assert png is not None, message
    assert Path(png).exists()


@pytest.mark.skipif(not video_mod.ffmpeg_available, reason="محتاج ffmpeg")
def test_make_video_from_images(settings, tmp_path):
    if not video_mod.ffmpeg_available(settings):
        pytest.skip("ffmpeg مش موجود")
    first = _png(tmp_path / "a.png", (320, 180))
    second = _png(tmp_path / "b.png", (320, 180))
    out = tmp_path / "out.mp4"
    ok, message = make_video(
        settings,
        [{"image": str(first), "seconds": 1}, {"image": str(second), "seconds": 1}],
        out,
        size=(320, 180),
    )
    assert ok, message
    assert out.exists() and out.stat().st_size > 0


def test_make_video_errors(settings, tmp_path):
    ok, message = make_video(settings, [], tmp_path / "x.mp4")
    assert not ok and "سلايدات" in message

    ok, message = make_video(settings, [{"image": str(tmp_path / "مفيش.png")}], tmp_path / "x.mp4")
    assert not ok and "مفيش صورة" in message

    ok, message = make_video(settings, [{"seconds": 2}], tmp_path / "x.mp4")
    assert not ok and "image" in message


def test_video_from_prompt_is_a_documented_hook(settings, tmp_path):
    ok, message = video_from_prompt("فيديو عن الشبكات", tmp_path / "x.mp4", settings)
    assert not ok
    assert "make_video" in message and "VIDEO_MODEL" in message

    active = replace(settings, video_model="runway:gen3")
    ok, message = video_from_prompt("فيديو", tmp_path / "x.mp4", active)
    assert not ok and "hook" in message


# ----------------------------- الأدوات -----------------------------


def _call(settings, name, camera=None, vision=None, deps_overrides=None, **arguments) -> str:
    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        TextPart,
        ToolCallPart,
        ToolReturnPart,
    )
    from pydantic_ai.models.function import FunctionModel

    from kik.agent_factory import build_agent, build_deps

    def script(messages, info):
        returns = [
            part
            for message in messages
            if isinstance(message, ModelRequest)
            for part in message.parts
            if isinstance(part, ToolReturnPart)
        ]
        if returns:
            return ModelResponse(parts=[TextPart(str(returns[0].content))])
        return ModelResponse(parts=[ToolCallPart(name, arguments, tool_call_id="t1")])

    deps = build_deps(
        settings,
        with_scheduler=False,
        google=StubGoogle(),
        images=StubImages(),
        camera=camera,
        vision=vision,
    )
    if deps_overrides:
        deps = replace(deps, **deps_overrides)
    agent = build_agent(settings, model=FunctionModel(script))
    return str(agent.run_sync("اختبر", deps=replace(deps, chat_id="test")).output)


def test_tool_take_photo(settings):
    camera = StubCamera()
    camera.out_dir = settings.workspace_dir / "camera"
    text = _call(settings, "take_photo", camera=camera, vision=StubVision())
    assert "اتصورت" in text
    assert camera.captures == 1


def test_tool_take_photo_without_camera(settings):
    text = _call(settings, "take_photo", deps_overrides={"camera": None, "vision": None})
    assert "مش متاحة" in text


def test_tool_look_through_camera(settings):
    camera = StubCamera()
    camera.out_dir = settings.workspace_dir / "camera"
    vision = StubVision()
    text = _call(settings, "look_through_camera", camera=camera, vision=vision, question="ايه ده؟")
    assert "شايف صورة" in text
    assert vision.questions == ["ايه ده؟"]


def test_tool_ask_about_image(settings):
    _png(settings.workspace_dir / "images" / "test.png")
    vision = StubVision()
    text = _call(settings, "ask_about_image", vision=vision, path="images/test.png", question="فيها ايه؟")
    assert "شايف صورة" in text
    assert vision.questions == ["فيها ايه؟"]


def test_tool_ask_about_image_outside_workspace(settings):
    text = _call(settings, "ask_about_image", vision=StubVision(), path="../../etc/passwd")
    assert "مرفوض" in text


def test_tool_edit_image(settings):
    _png(settings.workspace_dir / "images" / "big.png")
    text = _call(
        settings,
        "edit_image",
        path="images/big.png",
        op="resize",
        width=40,
        out_name="small.png",
    )
    assert "اتعدلت" in text
    assert (settings.workspace_dir / "images" / "small.png").exists()


def test_tool_edit_image_ai_without_model(settings):
    _png(settings.workspace_dir / "images" / "src.png")
    text = _call(settings, "edit_image_ai", path="images/src.png", instruction="حولها كارتون")
    assert "IMAGE_MODEL" in text


def test_tool_make_video(settings):
    if not video_mod.ffmpeg_available(settings):
        pytest.skip("ffmpeg مش موجود")
    _png(settings.workspace_dir / "images" / "slide.png", (320, 180))
    text = _call(
        settings,
        "make_video",
        slides=[{"image": "images/slide.png", "seconds": 1}],
        out_name="demo.mp4",
    )
    assert "الفيديو اتعمل" in text
    assert (settings.workspace_dir / "videos" / "demo.mp4").exists()


def test_tool_make_video_from_prompt(settings):
    text = _call(settings, "make_video_from_prompt", prompt="فيديو عن القهوة")
    assert "make_video" in text
