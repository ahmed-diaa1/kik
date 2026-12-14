"""النسخة اللي بتتوزع لازم تكون نضيفة: مفيش أي أثر شخصي لأي حد فيها.

الفحص بيغطي الكود والبرومبتات والاختبارات **وأي مجلد قوالب/بريستات/أمثلة**،
عشان مرحلة جديدة ماتقدرش ترجّع بيانات شخصية من الشباك.
"""
from __future__ import annotations

import re
from pathlib import Path

# العلامات متجمّعة من أجزاء عشان الملف ده نفسه مايبقاش فيه علامة صريحة.
# كلمات عامة زي "مزرعة" مش علامة شخصية، فمش داخلة هنا.
MARKERS = (
    "أح" + "مد",
    "Ah" + "med",
    "0109" + "8932856",
    "جامعة " + "القاهرة",
    "Dia" + "a",
    "د" + "ياء",
)
SELF = "test_no_personal_data.py"

SHIPPED = (
    "README.md",
    "run.py",
    "routes.json",
    "pyproject.toml",
    ".env.example",
)

# أي مجلد فيه قوالب أو بريستات أو أمثلة بيتفحص كله
TEMPLATE_DIRS = ("presets", "templates", "samples", "examples", "assets", "design")
CODE_DIRS = ("prompts", "src", "tests")

TEXT_SUFFIXES = {".py", ".md", ".txt", ".json", ".yaml", ".yml", ".csv", ".html", ".j2", ".toml"}
SKIP_DIRS = {"data", ".git", "__pycache__", ".pytest_cache", "build", "dist", ".venv"}

# أرقام/إيميلات مسموحة لأنها أمثلة محايدة معروفة
ALLOWED_NUMBERS = {"123456789", "0123456789", "1234567890", "0000000000"}
# نطاقات محايدة/خدمية: مثال، توثيق، خدمات مش حساب شخصي
ALLOWED_EMAIL_DOMAINS = {
    "example.com", "example.org", "example.net", "example.edu",
    "localhost", "github.com", "b.com",
}

PHONE_RE = re.compile(r"(?:\+?20|0)?1[0125]\d{8}\b")
LONG_DIGITS_RE = re.compile(r"\b\d{9,}\b")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def _shipped_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for name in SHIPPED:
        path = root / name
        if path.exists():
            files.append(path)
    # كل ملفات requirements (فيه منها كذا ملف دلوقتي)
    files.extend(sorted(root.glob("requirements*.txt")))
    for folder in CODE_DIRS + TEMPLATE_DIRS:
        base = root / folder
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if path.name == SELF or not path.is_file():
                continue
            if path.suffix not in TEXT_SUFFIXES:
                continue
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            files.append(path)
    return files


def test_no_personal_markers_in_shipped_files(settings):
    root = Path(settings.repo_root)
    offenders: list[str] = []
    for path in _shipped_files(root):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for marker in MARKERS:
            if marker in text:
                offenders.append(f"{path.relative_to(root)} فيه: {marker}")
    assert not offenders, "أثر شخصي في النسخة اللي بتتوزع:\n" + "\n".join(offenders)


def test_no_real_phone_numbers_or_emails(settings):
    """حتى لو الاسم مش مكتوب، رقم تليفونه أو إيميله مايتسربش في قالب."""
    root = Path(settings.repo_root)
    offenders: list[str] = []
    for path in _shipped_files(root):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for match in PHONE_RE.findall(text):
            if match.strip("+") in ALLOWED_NUMBERS:
                continue
            offenders.append(f"{path.relative_to(root)} فيه رقم يشبه تليفون: {match}")
        for match in LONG_DIGITS_RE.findall(text):
            if match in ALLOWED_NUMBERS:
                continue
            if len(set(match)) == 1:  # 0000000 أو 1111111 = أرقام تجربة
                continue
            offenders.append(f"{path.relative_to(root)} فيه رقم طويل: {match}")
        for email in EMAIL_RE.findall(text):
            local, _, domain = email.partition("@")
            domain = domain.lower()
            if domain in ALLOWED_EMAIL_DOMAINS:
                continue
            if len(local) <= 2:  # a@b.com وأمثالها: أسماء تجربة
                continue
            offenders.append(f"{path.relative_to(root)} فيه إيميل: {email}")
    assert not offenders, "بيانات اتصال في النسخة اللي بتتوزع:\n" + "\n".join(offenders)


def test_template_folders_exist_or_are_absent_cleanly(settings):
    """أي مجلد قوالب موجود لازم يكون نضيف ومقروء (مش ملفات عشوائية)."""
    root = Path(settings.repo_root)
    for folder in TEMPLATE_DIRS:
        base = root / folder
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if path.is_file():
                assert path.suffix in TEXT_SUFFIXES, f"ملف مش متوقع في {folder}: {path.name}"


def test_voice_and_lessons_templates_ship_empty(settings):
    root = Path(settings.repo_root)
    voice = (root / "prompts" / "owner_voice.md").read_text(encoding="utf-8")
    lessons = (root / "prompts" / "lessons.md").read_text(encoding="utf-8")
    assert "state: empty" in voice
    assert "state: empty" in lessons


def test_personal_files_live_outside_the_code(settings):
    from kik.personalise import lessons_path, voice_path

    assert "data" in str(voice_path(settings))
    assert "data" in str(lessons_path(settings))
    assert "prompts" not in str(voice_path(settings))


def test_scanner_catches_personal_contact():
    """التأكد إن الفحص نفسه شغال: لو حد حط إيميل أو رقم حقيقي، بيتلقط."""
    fake = "كلمني على ahmed.diaa" + "@gmail.com أو 0100" + "1234567"
    assert EMAIL_RE.findall(fake), "الفحص مش شايف الإيميل"
    assert PHONE_RE.findall(fake), "الفحص مش شايف الرقم"


def test_scanner_allows_synthetic_contact():
    fake = "a@b.com و test@example.com و 123456789 و 0000000000"
    emails = [
        email
        for email in EMAIL_RE.findall(fake)
        if email.split("@", 1)[-1].lower() not in ALLOWED_EMAIL_DOMAINS
        and len(email.partition("@")[0]) > 2
    ]
    numbers = [
        number for number in LONG_DIGITS_RE.findall(fake) if number not in ALLOWED_NUMBERS
    ]
    assert emails == [] and numbers == []


def test_presets_readme_has_no_personal_data(settings):
    root = Path(settings.repo_root)
    readme = root / "presets" / "README.md"
    assert readme.exists(), "مجلد presets لازم يكون فيه README يشرح القاعدة"
    text = readme.read_text(encoding="utf-8")
    for marker in MARKERS:
        assert marker not in text
