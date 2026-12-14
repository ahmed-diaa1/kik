"""موديلات جوجل بتتقفل مع الوقت: لازم مفيش معرّف مسحوب في أي ملف بيتوزع."""
from __future__ import annotations

from pathlib import Path

from kik.setup_cmd import MODEL_CHOICES

# بنقسّم الأسماء عشان الملف ده نفسه مايتحسبش مخالف
RETIRED = ("gemini-2." + "5-flash", "gemini-2." + "0-flash", "gemini-1." + "5-flash")
SHIPPED = (".py", ".md", ".json", ".txt", ".example")


def test_no_retired_model_id_in_shipped_files():
    root = Path(__file__).resolve().parent.parent
    offenders = []
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix not in SHIPPED:
            continue
        if any(part in {".git", "data", "__pycache__", ".venv"} for part in path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for name in RETIRED:
            if name in text:
                offenders.append(f"{path.relative_to(root)} فيه {name}")
    assert not offenders, "موديل مسحوب:\n" + "\n".join(offenders)


def test_google_choice_uses_latest_alias():
    google = next(choice for choice in MODEL_CHOICES if choice[0] == "google")
    assert google[3] == "google:gemini-flash-latest"


def test_router_defaults_use_latest_alias():
    from kik.router import DEFAULT_ROUTES

    text = str(DEFAULT_ROUTES)
    assert "gemini-flash-latest" in text
    assert "gemini-2." + "5-flash" not in text
