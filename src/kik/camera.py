"""الكاميرا: صورة من كاميرا اللابتوب، وبعدها سؤال عليها.

لو مفيش opencv أو مفيش كاميرا أو الكاميرا مشغولة، بترجع رسالة عربي مفهومة
بدل ما تقع.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

os.environ.setdefault("OPENCV_LOG_LEVEL", "SILENT")
os.environ.setdefault("OPENCV_VIDEOIO_DEBUG", "0")


def camera_present(index: int = 0) -> bool:
    """فحص رخيص: فيه كاميرا على الجهاز أصلاً؟ (على لينكس بنبص على /dev/video*)"""
    if sys.platform.startswith("linux"):
        return Path(f"/dev/video{index}").exists()
    return True


def _prepare_cv2():
    """بيستورد opencv ويسكّت اللوج بتاعه (بيكتب على stderr من جوه C++)."""
    import cv2

    try:
        cv2.setLogLevel(0)
    except Exception:  # noqa: BLE001
        pass
    return cv2


def cv2_available() -> bool:
    try:
        import cv2  # noqa: F401

        return True
    except Exception:  # noqa: BLE001
        return False


def opencv_hint() -> str:
    return "سطّب الكاميرا: pip install -r requirements-vision.txt (فيه opencv)"


class Camera:
    """الكاميرا ككائن، عشان التجربة والاختبارات يحطوا مكانها نسخة وهمية."""

    def __init__(self, index: int = 0, out_dir: Path | None = None):
        self.index = int(index)
        self.out_dir = Path(out_dir) if out_dir else Path(".")
        self._failure: str | None = None

    def available(self) -> tuple[bool, str]:
        if not cv2_available():
            return False, "مفيش مكتبة كاميرا متسطبة. " + opencv_hint()
        return True, "تمام"

    def capture(self, warmup: int = 3) -> tuple[Path | None, str]:
        ok, why = self.available()
        if not ok:
            return None, why
        if self._failure:
            return None, self._failure
        cv2 = _prepare_cv2()

        capture = None
        try:
            capture = cv2.VideoCapture(self.index)
            if not capture.isOpened():
                self._failure = (
                    "مش لاقي كاميرا شغالة. اتأكد إنها متوصلة، وإن مفيش برنامج تاني "
                    "شغّال عليها، وإن ويندوز مدّي إذن الكاميرا للتطبيق "
                    "(Settings > Privacy > Camera)."
                )
                return None, self._failure

            frame = None
            for _ in range(max(1, warmup)):
                good, candidate = capture.read()
                if good:
                    frame = candidate
            if frame is None:
                return None, "الكاميرا اتفتحت بس مارجعتش صورة. جرب تاني."

            self.out_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            path = self.out_dir / f"camera-{stamp}.jpg"
            if not cv2.imwrite(str(path), frame):
                return None, "مش قادر أحفظ الصورة على الديسك."
            return path, "اتصورت"
        except Exception as exc:  # noqa: BLE001
            return None, f"الكاميرا وقعت: {type(exc).__name__}: {exc}"
        finally:
            if capture is not None:
                try:
                    capture.release()
                except Exception:  # noqa: BLE001
                    pass
