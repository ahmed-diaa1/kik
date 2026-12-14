"""من الهدف لتعديل: كيك يقرأ كوده ويقترح تعديل، والبوابة هي الحكم.

الفصل مقصود:
- هنا: الموديل بيقترح ملف واحد ومحتواه، بحدود صريحة على المسارات.
- `gate.py`: بينسخ الريبو، بيشغّل الاختبارات، وبيرجع لو فشلت.
- `approve`: صاحب اللابتوب بس هو اللي بيطبّق.

يعني مفيش تعديل بيوصل للكود الشغال من غير اختبارات ناجحة + موافقة صريحة.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..config import Settings
from .gate import create_proposal, run_gate

# نفس النطاق اللي البوابة بتسمح بيه بالظبط: أدوات كيك بس.
# الملفات الأساسية والاختبارات ممنوعة، عشان مايعدّلش اللي بيحكم عليه.
ALLOWED_PREFIXES = ("src/kik/tools/",)
FORBIDDEN_PARTS = ("prompts/", ".env", "data/", "skills/", "requirements", "pyproject.toml", "run.py", "../")
MAX_CONTENT = 200_000

DEV_INSTRUCTIONS = (
    "انت بتراجع كود نفسك. المطلوب: تعديل واحد صغير بيحل مشكلة حقيقية.\n"
    "ردّك لازم يكون JSON بس:\n"
    '{"file": "src/kik/name.py", "reason": "المشكلة في سطر", "content": "محتوى الملف كامل"}\n'
    "ممنوع تلمس prompts/ أو .env أو data/ أو skills/ أو ملفات الإعدادات، "
    "وممنوع تعديل الاختبارات عشان تخليها تعدي. لو مفيش تعديل آمن، رجّع "
    '{"file": "", "reason": "السبب", "content": ""}.'
)


class SelfDevError(ValueError):
    pass


@dataclass
class Proposal:
    proposal_id: str
    file: str
    reason: str
    gate_passed: bool
    detail: str

    def message(self) -> str:
        if not self.proposal_id:
            return self.detail
        if self.gate_passed:
            return (
                f"اقتراح {self.proposal_id} عدّى الاختبارات ({self.file}). "
                f"لسه مش مطبّق: `python run.py improve approve {self.proposal_id}`"
            )
        return f"اقتراح {self.proposal_id} فشل في الاختبارات، واتشال. {self.detail}"


def _check_target(relative: str) -> str:
    clean = (relative or "").strip().replace("\\", "/")
    if not clean:
        raise SelfDevError("مفيش ملف في الرد.")
    if clean.startswith("/") or ".." in clean:
        raise SelfDevError("مسار مرفوض.")
    if any(part in clean for part in FORBIDDEN_PARTS):
        raise SelfDevError(f"ممنوع تعديل {clean}.")
    if not clean.startswith(ALLOWED_PREFIXES):
        raise SelfDevError(f"{clean} برّه النطاق المسموح (src/kik أو tests بس).")
    return clean


def parse_patch(text: str) -> tuple[str, str, str]:
    body = (text or "").strip()
    if body.startswith("```"):
        parts = body.split("```")
        body = parts[1] if len(parts) >= 3 else body
        body = body.split("\n", 1)[1] if "\n" in body else body
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise SelfDevError(f"الرد مش JSON مفهوم: {exc}") from exc
    file = _check_target(str(data.get("file", ""))) if data.get("file") else ""
    content = str(data.get("content", ""))
    if file and not content.strip():
        raise SelfDevError("محتوى الملف فاضي.")
    if len(content) > MAX_CONTENT:
        raise SelfDevError("المحتوى أكبر من الحد.")
    return file, str(data.get("reason", ""))[:300], content


def propose_from_goal(
    settings: Settings,
    goal: str,
    deps=None,
    build_agent: Callable[[], object] | None = None,
    run_gate_now: bool = True,
) -> Proposal:
    """بيقرأ الكود، بيقترح تعديل، وبيعديه على البوابة (اختبارات). مفيش تطبيق هنا."""
    from ..agent_factory import default_model

    if build_agent is not None:
        agent = build_agent()
    else:
        from pydantic_ai import Agent

        from ..tools.files import register_files_tools

        agent = Agent(
            default_model(settings),
            deps_type=type(deps),
            instructions=DEV_INSTRUCTIONS,
            retries=1,
            name="selfdev",
        )
        register_files_tools(agent)

    prompt = f"الهدف: {goal}\nاقرأ الكود اللي محتاجه، وبعدين رجّع JSON بتعديل واحد صغير."
    run = getattr(agent, "run_sync", None)
    raw = str(run(prompt, deps=deps).output) if run is not None else str(agent(prompt))

    try:
        file, reason, content = parse_patch(raw)
    except SelfDevError as exc:
        return Proposal("", "", "", False, str(exc))
    if not file:
        return Proposal("", "", reason or "مفيش تعديل", False, f"مفيش تعديل آمن: {reason}")

    proposal_id, problem = create_proposal(settings, reason or f"تحسين: {goal}", {file: content})
    if not proposal_id:
        return Proposal("", file, reason, False, problem)

    if not run_gate_now:
        return Proposal(proposal_id, file, reason, False, "مستني البوابة.")

    result = run_gate(settings, proposal_id)
    return Proposal(proposal_id, file, reason, bool(result.ok), result.summary())
