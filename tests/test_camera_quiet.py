"""الكاميرا: رسالة عربي واحدة، من غير دوشة opencv، ومش بتحاول تاني كل مرة."""
from __future__ import annotations

import os
import sys

from kik import camera as cam


def test_opencv_log_level_is_silenced():
    assert os.environ.get("OPENCV_LOG_LEVEL") == "SILENT"


def test_failure_is_remembered_not_retried(tmp_path, monkeypatch):
    class FakeCapture:
        def isOpened(self):
            return False

        def release(self):
            pass

    class FakeCv2:
        VideoCapture = staticmethod(lambda index: FakeCapture())

    monkeypatch.setitem(sys.modules, "cv2", FakeCv2())
    monkeypatch.setattr(cam, "cv2_available", lambda: True)
    c = cam.Camera(0, tmp_path / "cam")
    first = c.capture()[1]
    second = c.capture()[1]
    assert first == second
    assert "Settings > Privacy > Camera" in first


def test_camera_present_helper():
    # على لينكس الفحص رخيص ومش بيفتح أي جهاز
    assert isinstance(cam.camera_present(0), bool)
