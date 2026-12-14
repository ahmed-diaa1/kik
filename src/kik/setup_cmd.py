"""تسطيب من أمر واحد: يفحص الجهاز، يثبّت الناقص، ويسأل على المفتاحين.

مبدأ التصميم: كل خطوة بتقول بتعمل إيه قبل ما تعمله، والمفاتيح بتتكتب في
`.env` على جهاز صاحب الحساب بس، وبتتطبع مقنّعة (آخر 4 حروف) — مش كاملة.

`python run.py setup`        تسطيب تفاعلي
`python run.py setup --yes`  يقبل الافتراضيات من غير أسئلة
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

MIN_PYTHON = (3, 10)

MODEL_CHOICES = (
    (
        "openrouter",
        "Muse Spark Open عبر OpenRouter (مفتاح من openrouter.ai/settings/keys)",
        "OPENROUTER_API_KEY",
        "openrouter:meta/muse-spark-open",
    ),
    ("google", "Gemini (مجاني بحدود، مفتاح من aistudio.google.com)", "GEMINI_API_KEY", "google:gemini-flash-latest"),
    ("openai", "OpenAI (مفتاح مدفوع من platform.openai.com)", "OPENAI_API_KEY", "openai:gpt-4o-mini"),
    ("anthropic", "Anthropic (مفتاح مدفوع)", "ANTHROPIC_API_KEY", "anthropic:claude-sonnet-4-5"),
    ("ollama", "موديل محلي على الجهاز (من غير فلوس، محتاج Ollama)", "", "ollama:qwen2.5:3b"),
)

# اسم الباكدج على PyPI مش دايمًا اسم الموديول اللي بتستورده.
MODULE_ALIASES = {
    "python-telegram-bot": "telegram",
    "pydantic-ai-slim": "pydantic_ai",
    "apscheduler": "apscheduler",
    "sqlalchemy": "sqlalchemy",
    "python-dotenv": "dotenv",
    "google-api-python-client": "googleapiclient",
    "google-auth-oauthlib": "google_auth_oauthlib",
    "edge-tts": "edge_tts",
    "pillow": "PIL",
    "arabic-reshaper": "arabic_reshaper",
    "python-bidi": "bidi",
    "python-docx": "docx",
    "python-pptx": "pptx",
    "opencv-python": "cv2",
    "opencv-python-headless": "cv2",
    "faster-whisper": "faster_whisper",
    "piper-tts": "piper",
    "sherpa-onnx": "sherpa_onnx",
    "huggingface_hub": "huggingface_hub",
    "sqlite-vec": "sqlite_vec",
    "pypdf": "pypdf",
    "beautifulsoup4": "bs4",
    "pyyaml": "yaml",
    "tts": "TTS",
}

OPTIONAL_GROUPS = (
    ("requirements-embeddings.txt", "البحث في الذاكرة بالمعنى (fastembed، ~120 ميجا)"),
    ("requirements-stt.txt", "تفريغ الصوت محليًا (faster-whisper، ~200 ميجا + موديل)"),
    ("requirements-audio.txt", "صوت محلي (Piper) + أدوات صوت (sherpa-onnx)"),
    ("requirements-office.txt", "مستندات PDF/Word/PPTX/Excel (~131 ميجا للمتصفح)"),
    ("requirements-vision.txt", "كاميرا وميك (opencv + sounddevice)"),
)


@dataclass
class Plan:
    steps: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    installs: list[str] = field(default_factory=list)


def check_python(version: tuple[int, ...] | None = None) -> tuple[bool, str]:
    current = version or sys.version_info[:3]
    text = ".".join(str(part) for part in current)
    if tuple(current[:2]) < MIN_PYTHON:
        return False, f"بايثون {text} قديم. محتاج 3.10 أو أحدث."
    return True, f"بايثون {text} تمام."


def in_virtualenv() -> bool:
    return bool(os.environ.get("VIRTUAL_ENV")) or sys.prefix != getattr(sys, "base_prefix", sys.prefix)


def missing_requirements(path: Path) -> list[str]:
    """أسماء الباكدجات اللي في الملف ومش متسطبة (فحص استيراد تقريبي)."""
    if not path.exists():
        return []
    missing: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" in line and not line[0].isalpha():
            continue
        name = line.split("==")[0].split(">=")[0].split("[")[0].strip()
        if not name:
            continue
        module = MODULE_ALIASES.get(name.lower(), name.replace("-", "_"))
        try:
            __import__(module)
        except Exception:  # noqa: BLE001
            missing.append(name)
    return missing


def build_plan(root: Path, want_groups: list[str] | None = None) -> Plan:
    plan = Plan()
    ok, message = check_python()
    plan.steps.append(("✓ " if ok else "✗ ") + message)
    if not ok:
        plan.warnings.append("حدّث بايثون الأول قبل أي حاجة.")

    if not in_virtualenv():
        plan.warnings.append(
            "إنت مش جوه بيئة معزولة. الأفضل: python -m venv .venv وبعدها فعّلها، "
            "عشان المكتبات ماتلخبطش باقي الجهاز."
        )

    missing = missing_requirements(root / "requirements.txt")
    if missing:
        plan.installs.append("requirements.txt")
        plan.steps.append(f"ناقص من الأساسيات: {', '.join(missing[:6])}")
    else:
        plan.steps.append("الأساسيات متسطبة.")

    for filename, label in OPTIONAL_GROUPS:
        if want_groups is not None and filename not in want_groups:
            continue
        path = root / filename
        if not path.exists():
            continue
        gap = missing_requirements(path)
        if gap:
            plan.installs.append(filename)
            plan.steps.append(f"اختياري ناقص — {label}: {', '.join(gap[:4])}")
    return plan


def mask(secret: str) -> str:
    clean = (secret or "").strip()
    if not clean:
        return "(فاضي)"
    if len(clean) <= 8:
        return "*" * len(clean)
    return "*" * (len(clean) - 4) + clean[-4:]


def env_content(
    base: str,
    model: str,
    key_name: str = "",
    key_value: str = "",
    bot_token: str = "",
    owner_id: str = "",
) -> str:
    """بيبني محتوى .env من قالب .env.example، بالقيم اللي اتاخدت."""
    text = base or ""
    replacements = {
        "AGENT_MODEL": model,
        "TELEGRAM_BOT_TOKEN": bot_token,
        "OWNER_TELEGRAM_ID": owner_id,
    }
    if key_name:
        replacements[key_name] = key_value

    lines = text.splitlines()
    seen: set[str] = set()
    for index, line in enumerate(lines):
        for name, value in replacements.items():
            if line.startswith(f"{name}="):
                lines[index] = f"{name}={value}"
                seen.add(name)
    for name, value in replacements.items():
        if name in seen or not value:
            continue
        lines.append(f"{name}={value}")
    return "\n".join(lines).rstrip() + "\n"


def ask_secret(label: str) -> str:
    """بيسأل على مفتاح من غير ما يبان على الشاشة (لو مفيش تيرمنال بيرجع فاضي)."""
    try:
        import getpass

        return getpass.getpass(label).strip()
    except (EOFError, KeyboardInterrupt, OSError):
        return ""


def write_env(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return path


def run_install(root: Path, files: list[str], runner: Callable[..., Any] | None = None) -> tuple[bool, list[str]]:
    """بيثبّت الملفات المطلوبة بـpip. بيرجع (نجح؟، اللوج)."""
    if not files:
        return True, []
    runner = runner or subprocess.run
    log: list[str] = []
    for filename in files:
        path = root / filename
        if not path.exists():
            log.append(f"تخطيت {filename} (مش موجود)")
            continue
        command = [sys.executable, "-m", "pip", "install", "-r", str(path)]
        log.append("$ " + " ".join(command[1:]))
        try:
            result = runner(command, capture_output=True, text=True, timeout=1800)
        except Exception as exc:  # noqa: BLE001
            return False, log + [f"فشل: {type(exc).__name__}: {exc}"]
        code = getattr(result, "returncode", 1)
        if code != 0:
            tail = (getattr(result, "stderr", "") or "")[-400:]
            return False, log + [f"pip رجع {code}: {tail}"]
        log.append("تم.")
    return True, log


def telegram_steps(owner_id: str = "") -> str:
    who = f" ({owner_id})" if owner_id else ""
    return (
        "خطوات تليجرام:\n"
        "1. افتح تليجرام، كلّم @BotFather، ابعت /newbot، خد التوكن.\n"
        "2. حطه في .env في TELEGRAM_BOT_TOKEN (أو شغّل setup تاني وهو يسألك).\n"
        "3. كلّم @userinfobot عشان تعرف الآي دي بتاعك، وحطه في OWNER_TELEGRAM_ID.\n"
        f"4. شغّل: python run.py bot{who}.\n"
        "5. ابعت للبوت /start، وبعدها جرّب: 'ابعتلي موجز الصبح' أو 'علمني كذا من الصفر'.\n"
    )


def first_tries() -> str:
    return (
        "أول 5 حاجات تجربها:\n"
        "- 'فكّرني بمحاضرات بكرة' (بعد ما تحفظ الجدول)\n"
        "- 'لخّص الملف ده' (ابعت PDF أو DOCX)\n"
        "- 'سجّل بيع 20 كيلو بـ1400 وطلعلي تقرير الشهر'\n"
        "- 'البرنامج ده بيعمل إيه وإزاي أسطّبه على ويندوز 11'\n"
        "- 'علمني الشبكات من الصفر'\n"
    )
