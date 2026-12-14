"""دعم أنظمة التشغيل: ويندوز، لينكس (وكالي)، ماك.

الهدف: نفس الكود يشتغل في التلاتة، و`doctor` يقول كل نظام ناقصه إيه بالظبط
وبأمر التسطيب بتاعه — مش رسالة ويندوز على لينكس.
"""
from __future__ import annotations

import platform
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

SUPPORTED = ("windows", "linux", "macos")

INSTALL_HINTS = {
    "windows": {
        "ffmpeg": "winget install Gyan.FFmpeg (وبعدها افتح PowerShell جديد)",
        "portaudio": "بييجي مع wheel بتاع sounddevice على ويندوز",
        "fonts": "Arial موجود في C:/Windows/Fonts",
        "browser": "playwright install chromium",
    },
    "linux": {
        "ffmpeg": "sudo apt install ffmpeg",
        "portaudio": "sudo apt install libportaudio2 portaudio19-dev",
        "fonts": "sudo apt install fonts-noto-core fonts-kacst (عربي) — كالي بييجي ناقص خطوط عربي",
        "browser": "playwright install chromium && sudo apt install libnss3 libatk1.0-0 libasound2",
    },
    "macos": {
        "ffmpeg": "brew install ffmpeg",
        "portaudio": "brew install portaudio",
        "fonts": "خطوط عربي موجودة في النظام (Geeza Pro / Arial)",
        "browser": "playwright install chromium",
    },
}


@dataclass
class PlatformInfo:
    system: str
    distro: str
    release: str
    python: str
    is_kali: bool


def detect() -> PlatformInfo:
    raw = sys.platform
    if raw.startswith("win"):
        system = "windows"
    elif raw == "darwin":
        system = "macos"
    else:
        system = "linux"

    distro = ""
    release = platform.release()
    if system == "linux":
        try:
            text = Path("/etc/os-release").read_text(encoding="utf-8")
            for line in text.splitlines():
                if line.startswith("ID="):
                    distro = line.split("=", 1)[1].strip().strip('"').lower()
                elif line.startswith("VERSION_ID="):
                    release = line.split("=", 1)[1].strip().strip('"')
        except OSError:
            distro = ""
    return PlatformInfo(
        system=system,
        distro=distro,
        release=release,
        python=platform.python_version(),
        is_kali=distro in {"kali", "parrot"},
    )


def hints(system: str | None = None) -> dict[str, str]:
    info = detect()
    return INSTALL_HINTS.get(system or info.system, INSTALL_HINTS["linux"])


def check(system: str | None = None) -> list[tuple[str, str, str]]:
    """(الحاجة، الحالة، الأمر المقترح)."""
    info = detect()
    active = system or info.system
    tips = hints(active)
    rows: list[tuple[str, str, str]] = []

    rows.append(("النظام", active + (f" ({info.distro})" if info.distro else ""), ""))
    rows.append(("بايثون", info.python, ""))

    ffmpeg = shutil.which("ffmpeg")
    rows.append(("ffmpeg", "موجود" if ffmpeg else "مش موجود", "" if ffmpeg else tips["ffmpeg"]))

    try:
        import sounddevice  # noqa: F401

        rows.append(("مكتبة الميك (sounddevice)", "متسطبة", ""))
    except Exception:  # noqa: BLE001
        rows.append(("مكتبة الميك (sounddevice)", "مش متسطبة", tips["portaudio"]))

    try:
        import cv2  # noqa: F401

        rows.append(("الكاميرا (opencv)", "متسطبة", ""))
    except Exception:  # noqa: BLE001
        rows.append(("الكاميرا (opencv)", "مش متسطبة", "pip install -r requirements-vision.txt"))

    try:
        import playwright  # noqa: F401

        rows.append(("المتصفح (playwright)", "متسطب", ""))
    except Exception:  # noqa: BLE001
        rows.append(("المتصفح (playwright)", "مش متسطب", "pip install -r requirements-meetings.txt"))

    from .image_edit import find_font

    font = find_font()
    rows.append(("خط للعربي", font or "مفيش خط عربي", "" if font else tips["fonts"]))

    if info.is_kali:
        rows.append(
            ("كالي: تشغيل كـ root", "مستحسن تشغل بمستخدم عادي",
             "ماتشغّلش البوت بـ sudo؛ خلي البيانات في /home/<user>")
        )
    return rows


def format_check(system: str | None = None) -> str:
    lines = []
    ok_states = {"موجود", "متسطبة", "متسطب"}
    for name, status, hint in check(system):
        ok = (
            status in ok_states
            or name in {"النظام", "بايثون"}
            or (not hint and "/" in status)
            or status.startswith("مستحسن")
        )
        mark = "[OK]  " if ok else "[--]  "
        line = f"{mark} {name} - {status}"
        if hint:
            line += f"\n       ↳ {hint}"
        lines.append(line)
    return "\n".join(lines)


def python_launcher(system: str | None = None) -> str:
    """أمر بايثون الصح على الجهاز ده (ويندوز: py -3 لو موجود)."""
    active = system or detect().system
    if active == "windows":
        return "py -3" if shutil.which("py") else "python"
    return "python3" if shutil.which("python3") else "python"


def activate_command(system: str | None = None) -> str:
    """أمر تفعيل البيئة المعزولة على النظام ده."""
    active = system or detect().system
    if active == "windows":
        return r".\.venv\Scripts\Activate.ps1"
    return "source .venv/bin/activate"


def venv_command(launcher: str | None = None) -> str:
    return f"{launcher or python_launcher()} -m venv .venv"


def ffmpeg_hint(system: str | None = None) -> str:
    return hints(system)["ffmpeg"]


def enable_utf8(system: str | None = None) -> bool:
    """يخلي الكونسول يطبع العربي صح. بيرجع True لو غيّر حاجة."""
    changed = False
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", "") or "").lower().replace("-", "")
        if encoding in {"utf8", "utf8mb4"}:
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
            changed = True
        except Exception:  # noqa: BLE001
            continue
    if (system or detect().system) == "windows":
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
            changed = True
        except Exception:  # noqa: BLE001
            pass
    return changed
