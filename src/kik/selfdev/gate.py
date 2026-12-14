"""البوابة: التعديل بيتطبق في نسخة مؤقتة، بتتشغل عليها الاختبارات وتجربة كاملة،
وبعدها بس يقدر صاحب اللابتوب يوافق. الوكيل نفسه مابيوافقش على تعديله ابدًا.
"""
from __future__ import annotations

import difflib
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import Settings
from ..db import Database, new_id
from .protected import check_editable, normalize, scan_new_tokens

IGNORE = shutil.ignore_patterns(
    ".git",
    "data",
    ".venv",
    "venv",
    "__pycache__",
    "*.pyc",
    ".pytest_cache",
    ".env",
    "*.sqlite",
    "*.zip",
    "node_modules",
)

# المفاتيح مش بتتدخل جوه النسخة المؤقتة اللي بيتشغل عليها الاختبارات
SECRET_ENV_KEYS = {
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "TELEGRAM_BOT_TOKEN",
}

TEST_TIMEOUT = 600
SMOKE_TIMEOUT = 300


@dataclass
class GateStep:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class GateResult:
    proposal_id: str
    ok: bool
    steps: list[GateStep] = field(default_factory=list)
    diff: str = ""

    def summary(self) -> str:
        lines = [f"بوابة {self.proposal_id}: {'نجحت' if self.ok else 'فشلت'}"]
        for step in self.steps:
            mark = "OK " if step.ok else "FAIL"
            lines.append(f"  [{mark}] {step.name}" + (f" - {step.detail}" if step.detail else ""))
        if self.diff:
            lines.append("\n--- الفرق ---\n" + self.diff[:4000])
        return "\n".join(lines)


def _proposal_dir(settings: Settings, proposal_id: str) -> Path:
    return settings.selfdev_dir / "proposals" / proposal_id


def create_proposal(
    settings: Settings, reason: str, files: dict[str, str]
) -> tuple[str | None, str]:
    """يحفظ اقتراح تعديل على الديسك، من غير ما يلمس الكود الشغال."""
    if not files:
        return None, "مفيش ملفات في الاقتراح."
    if not (reason or "").strip():
        return None, "لازم تكتب سبب التعديل."

    for path in files:
        problem = check_editable(path)
        if problem:
            return None, problem

    proposal_id = new_id("edit")
    base = _proposal_dir(settings, proposal_id) / "files"
    base.mkdir(parents=True, exist_ok=True)
    for path, content in files.items():
        target = base / normalize(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    db = Database(settings.db_path)
    db.init()
    db.add_proposal(proposal_id, reason.strip(), [normalize(p) for p in files])
    return proposal_id, ""


def _build_diff(repo: Path, files: dict[str, str]) -> str:
    chunks: list[str] = []
    for path, content in files.items():
        target = repo / normalize(path)
        old = target.read_text(encoding="utf-8", errors="replace") if target.exists() else ""
        diff = difflib.unified_diff(
            old.splitlines(),
            content.splitlines(),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
            lineterm="",
        )
        chunks.extend(diff)
        chunks.append("")
    return "\n".join(chunks)


def _run(cmd: list[str], cwd: Path, env: dict[str, str], timeout: int) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return False, f"عدّى الوقت المسموح ({timeout} ثانية)."
    except OSError as exc:
        return False, f"مش قادر أشغل الأمر: {exc}"
    output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    tail = "\n".join(output.splitlines()[-25:])
    return proc.returncode == 0, tail


def run_gate(settings: Settings, proposal_id: str, python_exe: str | None = None) -> GateResult:
    db = Database(settings.db_path)
    db.init()
    proposal = db.get_proposal(proposal_id)
    if not proposal:
        return GateResult(proposal_id, False, [GateStep("تحميل الاقتراح", False, "مش موجود")])

    result = GateResult(proposal_id, False)
    base = _proposal_dir(settings, proposal_id) / "files"
    if not base.exists():
        result.steps.append(GateStep("تحميل الملفات", False, "مجلد الملفات مش موجود"))
        return result

    files: dict[str, str] = {}
    for path in proposal["files"]:
        problem = check_editable(path)
        if problem:
            result.steps.append(GateStep("فحص المسارات", False, problem))
            return result
        source = base / normalize(path)
        if not source.exists():
            result.steps.append(GateStep("فحص المسارات", False, f"ملف ناقص: {path}"))
            return result
        files[path] = source.read_text(encoding="utf-8")
    result.steps.append(GateStep("فحص المسارات", True, f"{len(files)} ملف"))

    violations: list[str] = []
    for path, content in files.items():
        live = settings.repo_root / normalize(path)
        old_text = live.read_text(encoding="utf-8", errors="replace") if live.exists() else ""
        violations.extend(scan_new_tokens(path, old_text, content))
    if violations:
        result.steps.append(GateStep("فحص الكود الخطر", False, "; ".join(violations)[:1500]))
        _finish(db, proposal, result)
        return result
    result.steps.append(GateStep("فحص الكود الخطر", True, "مفيش توكنات خطيرة جديدة"))

    python_exe = python_exe or sys.executable
    work_root = Path(tempfile.mkdtemp(prefix="ad-agent-gate-"))
    repo_copy = work_root / "repo"
    try:
        shutil.copytree(settings.repo_root, repo_copy, ignore=IGNORE)
        result.steps.append(GateStep("نسخة مؤقتة", True, str(repo_copy)))

        for path, content in files.items():
            target = repo_copy / normalize(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

        env = {key: value for key, value in os.environ.items() if key not in SECRET_ENV_KEYS}
        env.update({
            "PYTHONPATH": str(repo_copy / "src"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUTF8": "1",
            "AGENT_MODEL": "stub",
            "AD_AGENT_DATA_DIR": str(work_root / "data"),
            "ALLOW_WEB": "false",
            "TELEGRAM_BOT_TOKEN": "",
        })

        ok, output = _run(
            [python_exe, "-m", "compileall", "-q", "src", "run.py"], repo_copy, env, 120
        )
        result.steps.append(GateStep("سلامة الصياغة", ok, "" if ok else output))
        if not ok:
            _finish(db, proposal, result)
            return result

        ok, output = _run([python_exe, "-m", "pytest", "-q", "-x"], repo_copy, env, TEST_TIMEOUT)
        result.steps.append(GateStep("الاختبارات", ok, "" if ok else output))
        if not ok:
            _finish(db, proposal, result)
            return result

        ok, output = _run(
            [python_exe, "run.py", "dryrun", "--smoke"], repo_copy, env, SMOKE_TIMEOUT
        )
        result.steps.append(GateStep("تجربة كاملة بموديل وهمي", ok, "" if ok else output))
        if not ok:
            _finish(db, proposal, result)
            return result

        result.diff = _build_diff(settings.repo_root, files)
        result.ok = True
        _finish(db, proposal, result)
        return result
    finally:
        shutil.rmtree(work_root, ignore_errors=True)


def _finish(db: Database, proposal: dict[str, Any], result: GateResult) -> None:
    db.update_proposal(
        proposal["id"],
        status="passed" if result.ok else "failed",
        gate_log=result.summary()[:20000],
        diff=result.diff[:20000],
    )


def approve(settings: Settings, proposal_id: str) -> tuple[bool, str]:
    """تطبيق تعديل عدّى البوابة. ده بيحصل بموافقة صاحب اللابتوب بس."""
    db = Database(settings.db_path)
    db.init()
    proposal = db.get_proposal(proposal_id)
    if not proposal:
        return False, f"مفيش اقتراح بالرقم ده: {proposal_id}"
    if proposal["status"] != "passed":
        return False, f"الاقتراح حالته '{proposal['status']}'، لازم يعدي البوابة الأول."

    base = _proposal_dir(settings, proposal_id) / "files"
    applied: list[str] = []
    for path in proposal["files"]:
        problem = check_editable(path)
        if problem:
            return False, problem
        source = base / normalize(path)
        if not source.exists():
            return False, f"ملف ناقص في الاقتراح: {path}"
        target = settings.repo_root / normalize(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        applied.append(path)

    db.update_proposal(proposal_id, status="approved")
    _git_commit(settings.repo_root, f"self-edit {proposal_id}: {proposal['reason'][:60]}")
    return True, "اتطبق: " + ", ".join(applied)


def _git_commit(repo: Path, message: str) -> None:
    if not (repo / ".git").exists():
        return
    try:
        subprocess.run(["git", "-C", str(repo), "add", "-A"], capture_output=True, timeout=20)
        subprocess.run(
            ["git", "-C", str(repo), "commit", "-q", "-m", message],
            capture_output=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        pass
