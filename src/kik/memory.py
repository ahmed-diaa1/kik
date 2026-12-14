"""الذاكرة: ملفات Markdown في جيت. مفيش داتابيز، مفيش embeddings، بس ملفات تقدر تقراها بإيدك."""
from __future__ import annotations

import hashlib
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

INDEX_NAME = "MEMORY.md"
NOTES_DIR = "notes"
MAX_FILE_CHARS = 200_000


def _slug(text: str, limit: int = 40) -> str:
    ascii_only = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE).strip()
    ascii_only = re.sub(r"[\s_-]+", "-", ascii_only)
    return (ascii_only or "note")[:limit].strip("-") or "note"


class MemoryStore:
    """ملاحظات دائمة + فهرس، وكل كتابة بتتعملها commit في git."""

    def __init__(self, root: Path, git_enabled: bool = True):
        self.root = Path(root)
        self.git_enabled = git_enabled
        self._git_ok: bool | None = None

    # ---------- تهيئة ----------
    def init(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / NOTES_DIR).mkdir(parents=True, exist_ok=True)
        index = self.root / INDEX_NAME
        if not index.exists():
            index.write_text(
                "# الذاكرة\n\nكل سطر هنا ملاحظة دائمة. الملفات نفسها في مجلد notes/.\n\n",
                encoding="utf-8",
            )
        if self.git_enabled:
            self._ensure_git()

    def _git(self, *args: str) -> subprocess.CompletedProcess[str] | None:
        try:
            return subprocess.run(
                ["git", "-C", str(self.root), *args],
                capture_output=True,
                text=True,
                timeout=20,
            )
        except (OSError, subprocess.SubprocessError):
            return None

    def _ensure_git(self) -> bool:
        if self._git_ok is not None:
            return self._git_ok
        if not (self.root / ".git").exists():
            result = self._git("init", "-q")
            if result is None or result.returncode != 0:
                self._git_ok = False
                return False
            self._git("config", "user.email", "agent@localhost")
            self._git("config", "user.name", "Kik Agent")
            (self.root / ".gitignore").write_text("*.sqlite\n__pycache__/\n", encoding="utf-8")
            self._git("add", "-A")
            self._git("commit", "-q", "-m", "start memory")
        self._git_ok = True
        return True

    def commit(self, message: str) -> bool:
        if not self.git_enabled or not self._ensure_git():
            return False
        self._git("add", "-A")
        result = self._git("commit", "-q", "-m", message)
        return bool(result and result.returncode == 0)

    def git_log(self, limit: int = 10) -> str:
        if not self.git_enabled or not self._ensure_git():
            return "git مش متاح، الذاكرة بتتكتب من غير commits."
        result = self._git("log", f"-{limit}", "--pretty=%h %ad %s", "--date=short")
        if result is None or result.returncode != 0:
            return "مفيش commits لسه."
        return result.stdout.strip() or "مفيش commits لسه."

    # ---------- كتابة ----------
    def remember(self, text: str, tag: str = "notes") -> Path:
        text = (text or "").strip()
        if not text:
            raise ValueError("ملاحظة فاضية، مفيش حاجة تتكتب.")
        self.init()

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:6]
        name = f"{stamp}-{_slug(text)}-{digest}.md"
        path = self.root / NOTES_DIR / name
        path.write_text(
            f"---\ntag: {tag}\ncreated: {datetime.now().isoformat(timespec='seconds')}\n---\n\n{text}\n",
            encoding="utf-8",
        )

        index = self.root / INDEX_NAME
        line = f"- [{datetime.now().strftime('%Y-%m-%d')}] ({tag}) {text.splitlines()[0][:160]}\n"
        with index.open("a", encoding="utf-8") as handle:
            handle.write(line)

        self.commit(f"memory: {tag} - {text.splitlines()[0][:60]}")
        return path

    def write_note(self, name: str, body: str) -> Path:
        """ملف ملاحظة ثابت بالاسم (بيتحدّث بدل ما يتكرر)."""
        self.init()
        path = self.root / NOTES_DIR / f"{_slug(name, 60)}.md"
        path.write_text(body.rstrip() + "\n", encoding="utf-8")
        self.commit(f"memory: update {path.stem}")
        return path

    # ---------- قراءة ----------
    def index_text(self, limit: int = 4000) -> str:
        index = self.root / INDEX_NAME
        if not index.exists():
            return "(الذاكرة فاضية لسه)"
        text = index.read_text(encoding="utf-8", errors="replace")
        return text[-limit:] if len(text) > limit else text

    def _files(self) -> list[Path]:
        if not self.root.exists():
            return []
        return sorted(
            (self.root / NOTES_DIR).glob("*.md"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )

    def recall(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        words = [w for w in re.split(r"\W+", (query or "").lower()) if len(w) > 2]
        results: list[dict[str, Any]] = []
        for path in self._files()[:400]:
            try:
                body = path.read_text(encoding="utf-8", errors="replace")[:MAX_FILE_CHARS]
            except OSError:
                continue
            lowered = body.lower()
            score = sum(lowered.count(word) for word in words) if words else 0
            if score == 0 and words:
                continue
            results.append(
                {
                    "file": path.name,
                    "score": score,
                    "excerpt": body.strip()[:600],
                }
            )
        results.sort(key=lambda item: (-item["score"], item["file"]))
        return results[:limit]

    def stats(self) -> dict[str, int]:
        files = self._files()
        return {
            "notes": len(files),
            "index_lines": len(self.index_text(limit=10**6).splitlines()),
        }
