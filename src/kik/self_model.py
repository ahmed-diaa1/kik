"""ملف كيك عن نفسه: بيكتبه هو، وبيتقرا كل جلسة.

ملفات Markdown في data/self/ وليها git لوحدها، عشان أي تغيير في نظرته لنفسه
يبقى له تاريخ.
"""
from __future__ import annotations

import subprocess
from datetime import datetime
from pathlib import Path

MODEL_FILE = "model.md"
REVIEWS_DIR = "reviews"

SECTIONS = {
    "strengths": "## فين أنا كويس",
    "failures": "## فين فشلت",
    "lessons": "## اللي اتعلمته",
    "decisions": "## قرارات أخدتها وليه",
}

TEMPLATE = """# ملف كيك عن نفسه

أنا بكتب الملف ده بنفسي. مش تقرير لصاحبي، ده اللي أنا فاكره عن نفسي
عشان أبقى أحسن في المرة الجاية.

{strengths}

{lessons}

{failures}

{decisions}
"""

MAX_IN_PROMPT = 2500


class SelfModel:
    def __init__(self, root: Path, git_enabled: bool = True):
        self.root = Path(root)
        self.git_enabled = git_enabled
        self._git_ok: bool | None = None

    # ---------- تهيئة ----------
    @property
    def model_path(self) -> Path:
        return self.root / MODEL_FILE

    @property
    def reviews_dir(self) -> Path:
        return self.root / REVIEWS_DIR

    def init(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.reviews_dir.mkdir(parents=True, exist_ok=True)
        if not self.model_path.exists():
            self.model_path.write_text(
                TEMPLATE.format(**{key: value for key, value in SECTIONS.items()}),
                encoding="utf-8",
            )
        if self.git_enabled:
            self._ensure_git()

    def _git(self, *args: str):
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
            if self._git("init", "-q") is None:
                self._git_ok = False
                return False
            self._git("config", "user.email", "kik@localhost")
            self._git("config", "user.name", "Kik")
            (self.root / ".gitignore").write_text("*.tmp\n", encoding="utf-8")
            self._git("add", "-A")
            self._git("commit", "-q", "-m", "start self model")
        self._git_ok = True
        return True

    def commit(self, message: str) -> bool:
        if not self.git_enabled or not self._ensure_git():
            return False
        self._git("add", "-A")
        result = self._git("commit", "-q", "-m", message)
        return bool(result and result.returncode == 0)

    # ---------- قراءة ----------
    def read(self) -> str:
        if not self.model_path.exists():
            self.init()
        return self.model_path.read_text(encoding="utf-8", errors="replace")

    def for_prompt(self, limit: int = MAX_IN_PROMPT) -> str:
        text = self.read().strip()
        if not text:
            return "(لسه مفيش حاجة مكتوبة)"
        return text[-limit:] if len(text) > limit else text

    def history(self, limit: int = 10) -> str:
        if not self.git_enabled or not self._ensure_git():
            return "git مش متاح."
        result = self._git("log", f"-{limit}", "--pretty=%h %ad %s", "--date=short")
        if result is None or result.returncode != 0:
            return "مفيش تغييرات لسه."
        return result.stdout.strip() or "مفيش تغييرات لسه."

    # ---------- كتابة ----------
    def append(self, section: str, text: str) -> Path:
        """بيضيف سطر تحت قسم. القسم لازم يكون من SECTIONS."""
        key = (section or "").strip().lower()
        if key not in SECTIONS:
            raise ValueError(
                f"قسم مش معروف: {section}. المتاح: {', '.join(SECTIONS)}"
            )
        body = (text or "").strip()
        if not body:
            raise ValueError("مفيش نص يتكتب.")

        self.init()
        content = self.read()
        heading = SECTIONS[key]
        stamp = datetime.now().strftime("%Y-%m-%d")
        line = f"- [{stamp}] {body}"

        if heading in content:
            before, after = content.split(heading, 1)
            rest_lines = after.splitlines()
            insert_at = 1 if rest_lines and rest_lines[0].strip() == "" else 0
            rest_lines.insert(insert_at, line)
            content = before + heading + "\n" + "\n".join(rest_lines)
        else:
            content = content.rstrip() + f"\n\n{heading}\n{line}\n"

        self.model_path.write_text(content, encoding="utf-8")
        self.commit(f"self: {key} - {body.splitlines()[0][:60]}")
        return self.model_path

    # ---------- المراجعة الأسبوعية ----------
    def week_id(self, moment: datetime | None = None) -> str:
        moment = moment or datetime.now()
        year, week, _ = moment.isocalendar()
        return f"{year}-W{week:02d}"

    def review_path(self, week: str | None = None) -> Path:
        return self.reviews_dir / f"{week or self.week_id()}.md"

    def save_review(
        self,
        what_worked: str,
        what_didnt: str,
        one_change: str,
        stats: str = "",
        week: str | None = None,
    ) -> Path:
        self.init()
        week = week or self.week_id()
        path = self.review_path(week)
        body = [
            f"# مراجعة أسبوع {week}",
            "",
            f"مكتوبة: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            "",
            "## اللي اشتغل",
            (what_worked or "(مفيش حاجة اتكتبت)").strip(),
            "",
            "## اللي ماشتغلش",
            (what_didnt or "(مفيش حاجة اتكتبت)").strip(),
            "",
            "## تغيير واحد للاسبوع الجاي",
            (one_change or "(مفيش)").strip(),
        ]
        if stats.strip():
            body += ["", "## أرقام الأسبوع", stats.strip()]
        path.write_text("\n".join(body) + "\n", encoding="utf-8")
        self.append(
            "decisions",
            f"مراجعة {week}: هغيّر حاجة واحدة - {one_change.strip()[:160]}",
        )
        self.commit(f"review {week}")
        return path

    def reviews(self, limit: int = 5) -> list[Path]:
        if not self.reviews_dir.exists():
            return []
        return sorted(self.reviews_dir.glob("*.md"), reverse=True)[:limit]

    def latest_review(self) -> str:
        files = self.reviews()
        if not files:
            return "مفيش مراجعات لسه."
        return files[0].read_text(encoding="utf-8", errors="replace")

    def stats(self) -> dict:
        text = self.read()
        return {
            "chars": len(text),
            "entries": sum(1 for line in text.splitlines() if line.startswith("- [")),
            "reviews": len(list(self.reviews_dir.glob("*.md"))) if self.reviews_dir.exists() else 0,
        }
