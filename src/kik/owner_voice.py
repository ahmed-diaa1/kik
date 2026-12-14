"""صوت صاحب كيك: ملف الوصف + ملاحظات بتتضاف مع الوقت.

`prompts/owner_voice.md` هو الأساس (مكتوب من رسايله الحقيقية، ومحمي من التعديل
الذاتي). الملاحظات اللي كيك بيلاحظها بنفسه بتتكتب في
`data/self/owner_voice_notes.md` وبتتحمّل بعد الأساس.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

VOICE_FILE = "owner_voice.md"
NOTES_FILE = "owner_voice_notes.md"
MAX_IN_PROMPT = 3000
MAX_NOTES_IN_PROMPT = 1200


class OwnerVoice:
    def __init__(self, repo_root: Path, self_dir: Path):
        self.repo_root = Path(repo_root)
        self.self_dir = Path(self_dir)

    # ---------- الأساس ----------
    @property
    def baseline_path(self) -> Path:
        """الوصف الشخصي لو المستخدم بناه، وإلا القالب الفاضي اللي بيتوزع."""
        personal = self.self_dir.parent / "personal" / VOICE_FILE
        return personal if personal.exists() else self.repo_root / "prompts" / VOICE_FILE

    @property
    def notes_path(self) -> Path:
        return self.self_dir / NOTES_FILE

    def baseline(self) -> str:
        try:
            return self.baseline_path.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def version(self) -> str:
        head = self.baseline()[:400]
        for key in ("version", "built", "state"):
            match = re.search(rf"^{key}:\s*(\S+)", head, re.MULTILINE)
            if match:
                return match.group(1)
        return "؟"

    @property
    def state(self) -> str:
        """empty لو المستخدم لسه مابنى وصفه، built لو بناه."""
        head = self.baseline()[:200]
        if "state: empty" in head:
            return "empty"
        return "built" if "built:" in head else "unknown"

    # ---------- الملاحظات ----------
    def notes(self) -> str:
        try:
            return self.notes_path.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def append_note(self, note: str) -> Path:
        body = (note or "").strip()
        if len(body) < 5:
            raise ValueError("الملاحظة قصيرة أوي. اكتب حاجة تستاهل.")
        self.self_dir.mkdir(parents=True, exist_ok=True)
        header = "# ملاحظات على صوت صاحبي\n\nملاحظات كيك، مش نسخة من رسايله.\n"
        current = self.notes()
        if not current:
            current = header
        stamp = datetime.now().strftime("%Y-%m-%d")
        self.notes_path.write_text(
            current.rstrip() + f"\n- [{stamp}] {body}\n", encoding="utf-8"
        )
        return self.notes_path

    # ---------- للبرومبت ----------
    def for_prompt(self) -> str:
        base = self.baseline()
        if len(base) > MAX_IN_PROMPT:
            base = base[:MAX_IN_PROMPT]
        notes = self.notes()
        if notes:
            notes = notes[-MAX_NOTES_IN_PROMPT:]
        if not base and not notes:
            return "(مفيش وصف لصوت صاحبي لسه)"
        return base + ("\n\n### ملاحظات اتضافت بعدين\n" + notes if notes else "")

    def stats(self) -> dict:
        return {
            "version": self.version(),
            "baseline_chars": len(self.baseline()),
            "notes": sum(
                1 for line in self.notes().splitlines() if line.startswith("- [")
            ),
        }


def recent_user_messages(db, chat_id: str, limit: int = 15) -> list[str]:
    """آخر رسايل صاحبك في الشات ده، من التاريخ المحفوظ محليًا.

    على لابتوبه، المصدر هو رسايله لكيك في تليجرام، مش واتساب.
    """
    from pydantic_ai.messages import ModelRequest, UserPromptPart

    try:
        messages = db.load_history(chat_id)
    except Exception:  # noqa: BLE001
        return []

    out: list[str] = []
    for message in messages:
        if not isinstance(message, ModelRequest):
            continue
        for part in message.parts:
            if not isinstance(part, UserPromptPart):
                continue
            content = part.content
            if isinstance(content, str) and content.strip():
                out.append(content.strip())
            elif isinstance(content, list):
                for item in content:
                    text = getattr(item, "text", None)
                    if isinstance(text, str) and text.strip():
                        out.append(text.strip())
    return out[-max(1, limit) :]
