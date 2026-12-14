"""حدود الملفات: كل مسار لازم يفضل جوه مساحة الشغل، والمفاتيح ممنوعة."""
from __future__ import annotations

from pathlib import Path

SECRET_NAMES = {
    ".env",
    ".env.local",
    ".env.production",
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "credentials.json",
    "secrets.json",
    "secrets.yaml",
    "secrets.yml",
    ".netrc",
    ".pgpass",
}
SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".keystore", ".jks", ".ppk"}
SECRET_DIRS = {".ssh", ".gnupg", ".aws", ".config", "secrets", "credentials"}


class PathBlocked(ValueError):
    """مسار مرفوض: بره المسموح أو بيلف على أسرار."""


def is_secret_path(path: str | Path) -> bool:
    p = Path(str(path))
    if p.name.lower() in SECRET_NAMES:
        return True
    if p.suffix.lower() in SECRET_SUFFIXES:
        return True
    lowered = {part.lower() for part in p.parts}
    if lowered & SECRET_DIRS:
        return True
    return any(part.lower().startswith(".env") for part in p.parts)


def safe_join(root: Path, relative: str) -> Path:
    """يحوّل مسار نسبي لمسار مطلق جوه root، ويرفض أي خروج عنه."""
    root = Path(root).resolve()
    raw = (relative or ".").strip().replace("\\", "/")
    if raw in {"", "."}:
        return root

    candidate = Path(raw)
    if candidate.is_absolute():
        raise PathBlocked(f"المسار لازم يكون نسبي جوه مساحة الشغل، مش مطلق: {relative}")

    target = (root / candidate).resolve()
    if target != root and root not in target.parents:
        raise PathBlocked(f"المسار بيخرج بره مساحة الشغل: {relative}")
    if is_secret_path(candidate):
        raise PathBlocked(f"المسار ده محجوز للأسرار وممنوع: {relative}")
    return target


def display_path(root: Path, path: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(Path(root).resolve())).replace("\\", "/")
    except ValueError:
        return str(path)
