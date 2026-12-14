"""أكثر من مستخدم على نفس النسخة: عزل بيانات كل واحد في مجلده.

الافتراضي: مستخدم واحد (صاحب الحساب). لو `MULTIUSER=true`:
- كل مستخدم ليه مجلد `data/users/<id>/` فيه ذاكرته ودفتره وجلساته.
- اللي مش في القايمة (`OWNER_TELEGRAM_ID` + `ALLOWED_USERS`) بيترفض.
- ما فيش أي بيانات بتتشارك بين مستخدمين: لا ذاكرة، لا ملفات، لا دفتر.

الحدود المعروفة: أوامر الإدارة (الجوبات، الموافقات، التشخيص) لسه بتشتغل على
إعدادات صاحب الحساب الأساسي، وده مكتوب في README.
"""
from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any


def enabled(settings: Any) -> bool:
    return bool(getattr(settings, "multiuser", False))


def allowed_ids(settings: Any) -> tuple[int, ...]:
    base = tuple(getattr(settings, "owner_ids", ()) or ())
    extra = tuple(getattr(settings, "allowed_users", ()) or ())
    seen: list[int] = []
    for value in base + extra:
        if value not in seen:
            seen.append(value)
    return tuple(seen)


def is_allowed(settings: Any, user_id: int | str | None) -> bool:
    """المستخدم ده مسموح؟ في الوضع العادي: صاحب الحساب بس."""
    if user_id is None:
        return False
    try:
        number = int(str(user_id).strip())
    except (TypeError, ValueError):
        return False
    if not enabled(settings):
        return number in tuple(getattr(settings, "owner_ids", ()) or ())
    return number in allowed_ids(settings)


def user_dir(settings: Any, user_id: int | str) -> Path:
    safe = re.sub(r"[^0-9A-Za-z_-]", "", str(user_id)) or "unknown"
    return Path(getattr(settings, "data_dir", ".")) / "users" / safe


def settings_for(settings: Any, user_id: int | str) -> Any:
    """نسخة إعدادات لمستخدم معيّن، بمجلد بيانات مستقل."""
    if not enabled(settings):
        return settings
    folder = user_dir(settings, user_id)
    folder.mkdir(parents=True, exist_ok=True)
    active = replace(settings, data_dir=folder)
    try:
        active.ensure_dirs()
    except Exception:  # noqa: BLE001 - المجلدات بتتعمل عند أول استخدام
        pass
    return active


def list_users(settings: Any) -> list[tuple[int, Path, bool]]:
    """(الآي دي، مجلده، موجود ولا لسه)"""
    rows: list[tuple[int, Path, bool]] = []
    for user_id in allowed_ids(settings):
        folder = user_dir(settings, user_id)
        rows.append((user_id, folder, folder.exists()))
    return rows


def format_users(settings: Any) -> str:
    if not enabled(settings):
        return (
            "الوضع الحالي: مستخدم واحد (صاحب الحساب). "
            "لو عايز أكثر من واحد: MULTIUSER=true وALLOWED_USERS=id,id في .env"
        )
    rows = list_users(settings)
    if not rows:
        return "مفيش مستخدمين مسموحين."
    lines = [f"مستخدمين مسموحين ({len(rows)}):"]
    for user_id, folder, exists in rows:
        mark = "عنده بيانات" if exists else "لسه مابدأش"
        lines.append(f"- {user_id}: {folder} ({mark})")
    return "\n".join(lines)


def isolation_report(settings: Any) -> str:
    """تأكيد إن كل مستخدم ليه مجلد مختلف فعلاً (فحص سريع)."""
    rows = list_users(settings)
    dirs = [str(folder) for _, folder, _ in rows]
    if len(dirs) != len(set(dirs)):
        return "⚠️ فيه تعارض: مستخدمين ليهم نفس المجلد!"
    return f"عزل سليم: {len(dirs)} مستخدم، كل واحد ليه مجلد لوحده."
