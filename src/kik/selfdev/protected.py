"""قواعد إيه اللي الوكيل يقدر يعدله في نفسه، وإيه اللي ممنوع تمامًا.

المبدأ: الوكيل يعدّل أدواته المحلية (ملفات، ويب، ذاكرة، مجدول) وبرومبته.
أي حاجة بتوصل لحساب برّه (إيميل، كالندر، درايف، دفع)، أو بتشغّل أوامر،
أو بتلمس المفاتيح والصلاحيات، ممنوعة عليه حتى لو حاول.
"""
from __future__ import annotations

from fnmatch import fnmatch
from pathlib import PurePosixPath

# المسموح: أدوات محلية جديدة أو تعديل أدوات محلية موجودة، والبرومبت.
EDITABLE_GLOBS = (
    "src/kik/tools/*.py",
    "prompts/*.md",
)

# ممنوع حتى لو الـ glob سمح. أي ملف بيوصل لبرّه أو بيحدد الصلاحيات هنا.
PROTECTED_GLOBS = (
    ".env",
    ".env.*",
    # النواة والصلاحيات (بأسماء صريحة، لأن fnmatch بيخلي * يعدي على /)
    "src/kik/__init__.py",
    "src/kik/agent_factory.py",
    "src/kik/approvals.py",
    "src/kik/cli.py",
    "src/kik/config.py",
    "src/kik/db.py",
    "src/kik/deps.py",
    "src/kik/dryrun.py",
    "src/kik/google_api.py",
    "src/kik/google_auth.py",
    "src/kik/image_gen.py",
    "src/kik/memory.py",
    "src/kik/paths.py",
    "src/kik/providers.py",
    "src/kik/scheduler.py",
    "src/kik/stubs.py",
    "src/kik/telegram_bot.py",
    "src/kik/voice.py",
    "src/kik/self_model.py",
    "src/kik/promises.py",
    "src/kik/router.py",
    "src/kik/scout.py",
    "src/kik/language.py",
    "src/kik/quality.py",
    "src/kik/completion.py",
    "src/kik/meetings.py",
    "src/kik/lms.py",
    "src/kik/publisher.py",
    "src/kik/interpreter.py",
    "src/kik/meeting_qa.py",
    "src/kik/voice_clone.py",
    "src/kik/life_memory.py",
    "src/kik/secrets.py",
    "src/kik/video_summary.py",
    "src/kik/meeting_backends.py",
    "src/kik/meeting_report.py",
    "src/kik/audio_capture.py",
    "src/kik/image_source.py",
    "src/kik/reply_mode.py",
    "src/kik/runner.py",
    "src/kik/selfdev/*",
    # شخصية كيك وصوت صاحبه: بيتغيروا بإيد صاحبهم، مش بإيد كيك
    "prompts/identity.md",
    "prompts/owner_voice.md",
    "prompts/lessons.md",
    "src/kik/owner_voice.py",
    "src/kik/tools/voice_tools.py",
    "src/kik/tools/scout_tools.py",
    "src/kik/tools/quality_tools.py",
    "src/kik/tools/completion_tools.py",
    "src/kik/tools/meeting_tools.py",
    "src/kik/tools/lms_tools.py",
    "src/kik/tools/publish_tools.py",
    "src/kik/tools/interpreter_tools.py",
    "src/kik/tools/meeting_qa_tools.py",
    "src/kik/tools/lessons_tools.py",
    "src/kik/tools/voice_clone_tools.py",
    "src/kik/tools/life_memory_tools.py",
    # الأدوات اللي بتكتب برّه أو بتصرف أو بتمسك نفسه
    "src/kik/tools/self_tools.py",
    "src/kik/tools/local_media_tools.py",
    "src/kik/camera.py",
    "src/kik/vision.py",
    "src/kik/voice_chat.py",
    "src/kik/image_edit.py",
    "src/kik/video.py",
    "src/kik/tools/google_tools.py",
    "src/kik/tools/media_tools.py",
    "src/kik/tools/purchase_tools.py",
    "src/kik/tools/approvals_tools.py",
    # غير الكود
    "tests/*",
    "routes.json",
    "requirements.txt",
    "run.py",
    "pyproject.toml",
    "data/*",
    ".git/*",
)

# أي كلمة من دول ظهرت في سطر جديد = مرفوض
FORBIDDEN_TOKENS = (
    "subprocess",
    "os.system",
    "os.popen",
    "os.environ",
    "os.getenv",
    "eval(",
    "exec(",
    "__import__",
    "importlib",
    "shutil.rmtree",
    "os.remove",
    "os.unlink",
    "socket.",
    "requests.",
    "urllib.request",
    "ctypes",
    "pickle.loads",
    # مسارات بتوصل لبرّه أو للصلاحيات
    "google_api",
    "googleapiclient",
    "google_auth",
    "approvals",
    "image_gen",
    "edge_tts",
    "smtplib",
    "imaplib",
    "ftplib",
    "send_message",
    "send_voice",
    "telegram",
)


def normalize(path: str) -> str:
    clean = str(PurePosixPath(str(path).replace("\\", "/")))
    while clean.startswith("./"):
        clean = clean[2:]
    return clean


def check_editable(path: str) -> str | None:
    """None = مسموح. غير كده = سبب الرفض بالعربي."""
    clean = normalize(path)
    if not clean or clean in {"", "."}:
        return "مسار فاضي."
    if ".." in clean.split("/"):
        return f"مسار فيه .. ممنوع: {path}"
    for pattern in PROTECTED_GLOBS:
        if fnmatch(clean, pattern):
            return f"الملف ده محمي وممنوع التعديل: {clean}"
    for pattern in EDITABLE_GLOBS:
        if fnmatch(clean, pattern):
            return None
    return (
        f"الملف ده بره نطاق التعديل الذاتي: {clean}. المسموح بس: "
        + " أو ".join(EDITABLE_GLOBS)
    )


def _lines(text: str) -> set[str]:
    return {line.strip() for line in (text or "").splitlines()}


def scan_new_tokens(path: str, old_text: str, new_text: str) -> list[str]:
    """بيرجع قائمة المخالفات: توكنات خطيرة اتضافت في النسخة الجديدة."""
    old_lines = _lines(old_text)
    violations: list[str] = []
    for line in (new_text or "").splitlines():
        stripped = line.strip()
        if not stripped or stripped in old_lines or stripped.startswith("#"):
            continue
        for token in FORBIDDEN_TOKENS:
            if token in stripped:
                violations.append(f"{path}: سطر جديد فيه '{token}' -> {stripped[:120]}")
    return violations
