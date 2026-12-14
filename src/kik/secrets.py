"""مخزن أسرار محلي لبيانات دخول البوابات.

- لو `keyring` متسطب: بنستخدم مخزن النظام (Credential Manager على ويندوز).
- غير كده: ملف `data/secrets.json` بصلاحية 600 (صاحبه بس يقراه)، **مش مشفّر**.
  ده مكتوب صريح في README، ومش هنقول إنه مشفّر وهو مش.

القيم عمرها ما بتتطبع: `describe()` بيرجع أسماء بس، و`get()` بيرجع القيمة
للاستخدام الداخلي من غير لوج.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .config import Settings

SERVICE = "kik-lms"


def keyring_available() -> bool:
    try:
        import keyring  # noqa: F401

        return True
    except Exception:  # noqa: BLE001
        return False


class SecretStore:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.path = Path(settings.data_dir) / "secrets.json"
        self.backend = "keyring" if keyring_available() else "file"

    # ---------- القراءة والكتابة ----------
    def _read_file(self) -> dict[str, str]:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    def _write_file(self, data: dict[str, str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def set(self, key: str, value: str) -> None:
        if self.backend == "keyring":
            import keyring

            keyring.set_password(SERVICE, key, value)
            return
        data = self._read_file()
        data[key] = value
        self._write_file(data)

    def get(self, key: str) -> str:
        if self.backend == "keyring":
            import keyring

            return keyring.get_password(SERVICE, key) or ""
        return self._read_file().get(key, "")

    def delete(self, key: str) -> None:
        if self.backend == "keyring":
            import keyring

            try:
                keyring.delete_password(SERVICE, key)
            except Exception:  # noqa: BLE001
                pass
            return
        data = self._read_file()
        data.pop(key, None)
        self._write_file(data)

    def keys(self) -> list[str]:
        if self.backend == "keyring":
            return []
        return sorted(self._read_file())

    def describe(self) -> str:
        where = (
            "مخزن أسرار النظام (keyring)"
            if self.backend == "keyring"
            else f"ملف محلي بصلاحية 600 (مش مشفّر): {self.path}"
        )
        names = self.keys()
        listed = ", ".join(names) if names else "مفيش"
        return f"المخزن: {where}\nالمفاتيح المحفوظة: {listed}"
