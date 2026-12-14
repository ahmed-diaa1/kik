#!/usr/bin/env python
"""نقطة التشغيل. كل حاجة بتبدأ من هنا:  python run.py <command>"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# opencv بيكتب تحذيرات C++ على الشاشة لو مفيش كاميرا. بنقفلها قبل أي import ليه.
os.environ.setdefault("OPENCV_LOG_LEVEL", "SILENT")
os.environ.setdefault("OPENCV_VIDEOIO_DEBUG", "0")

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from kik.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
