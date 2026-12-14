"""تجميع الوكيل: الموديل + البرومبت + الأدوات."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic_ai import Agent, RunContext

from .config import ConfigError, Settings
from .db import Database
from .deps import AgentDeps
from .memory import MemoryStore
from .owner_voice import OwnerVoice
from .promises import PromiseLedger
from .providers import build_model
from .scheduler import JobScheduler
from .self_model import SelfModel
from .tools import register_all

DEFAULT_PROMPT = """انت كيك (Kik): مساعد شخصي بيشتغل على لابتوب صاحبه، وبيتكلم معاه من تليجرام.

اتكلم بالمصري، من غير مقدمات. لو مش متأكد من حاجة قول مش متأكد.
عندك أدوات حقيقية، استخدمها بدل التخمين.
ممنوع تشغّل أوامر على الجهاز، ومفاتيح الـ API مش متاحة لك.
"""


IDENTITY_FILE = "identity.md"
LESSONS_FILE = "lessons.md"


def load_identity(settings: Settings) -> str:
    """شخصية كيك: ملف ثابت وله نسخة، مش إعداد في .env."""
    path = Path(settings.repo_root) / "prompts" / IDENTITY_FILE
    if path.exists():
        try:
            return path.read_text(encoding="utf-8").strip()
        except OSError:
            pass
    return "انت كيك (Kik): وكيل شخصي على لابتوب صاحبه."


def load_lessons(settings: Settings) -> str:
    """دروس المستخدم نفسه من data/personal (مفيش دروس جاهزة في النسخة)."""
    from .personalise import load_lessons as load_personal_lessons

    return load_personal_lessons(settings)


def identity_version(settings: Settings) -> str:
    path = Path(settings.repo_root) / "prompts" / IDENTITY_FILE
    try:
        head = path.read_text(encoding="utf-8")[:400]
    except OSError:
        return "؟"
    match = re.search(r"^version:\s*(\S+)", head, re.MULTILINE)
    return match.group(1) if match else "؟"


def load_prompt(settings: Settings) -> str:
    path = Path(settings.repo_root) / "prompts" / "system.md"
    if path.exists():
        try:
            return path.read_text(encoding="utf-8")
        except OSError:
            pass
    return DEFAULT_PROMPT


def _now(settings: Settings) -> tuple[str, str]:
    try:
        from zoneinfo import ZoneInfo

        moment = datetime.now(ZoneInfo(settings.timezone))
    except Exception:  # noqa: BLE001 - لو التايم زون مش معروف، نكمل بالتوقيت المحلي
        moment = datetime.now()
    return moment.strftime("%Y-%m-%d"), moment.strftime("%H:%M")


def build_instructions(ctx: RunContext[AgentDeps]) -> str:
    """البرومبت الكامل: شخصية كيك + طريقة الشغل + ملفه عن نفسه + وعوده + الذاكرة."""
    settings = ctx.deps.settings
    today, now = _now(settings)
    from .budget import trim as trim_tokens

    # ميزانية الذاكرة بالتوكنز، عشان السياق مايتعداش الحد
    memory = trim_tokens(ctx.deps.memory.index_text(limit=2000), limit=1500)

    operational = (
        load_prompt(settings)
        .replace("{owner_name}", settings.owner_name)
        .replace("{today}", today)
        .replace("{now}", now)
        .replace("{timezone}", settings.timezone)
        .replace("{memory}", memory)
    )

    self_model = "(لسه مفيش حاجة)"
    if ctx.deps.self_model is not None:
        self_model = ctx.deps.self_model.for_prompt()

    open_promises = "مفيش وعود مفتوحة."
    if ctx.deps.promises is not None:
        open_promises = ctx.deps.promises.format()

    owner_voice = ""
    if ctx.deps.owner_voice is not None:
        owner_voice = ctx.deps.owner_voice.for_prompt()

    from .skills import index_text as skills_index
    from .design import index_text as design_index
    from .language import language_instructions
    from .profession import depth_rules
    from .tech_support import explain_prompt, known_platforms

    parts = [
            load_identity(settings),
            "---",
            load_lessons(settings),
            "---",
            "## صوت صاحبي (وصف أسلوبه، عشان أفهمه وأكتب بصوته لو طلب)",
            owner_voice,
            "---",
            operational,
            explain_prompt(),
            depth_rules(settings),
            "## الأجهزة اللي أعرفها\n" + known_platforms(settings),
            language_instructions(settings),
            "## ملفي عن نفسي (أنا اللي كاتبه)",
            self_model,
            "## وعودي المفتوحة (أنا مسؤول عنها)",
            open_promises,
            "## مهاراتي",
            skills_index(settings),
    ]
    design_block = design_index(settings)
    if design_block:
        parts.extend(["## شكل شغلي", design_block])
    return "\n\n".join(parts)


_AGENT_CACHE: dict[tuple[str, str], object] = {}


def build_agent_for(settings: Settings, text: str, model=None):
    """وكيل مناسب للسؤال: موديل صغير وأدوات أقل لو السؤال بسيط."""
    from .speed import pick_model, tool_profile

    profile = tool_profile(text)
    chosen = model or pick_model(settings, text)
    key = (str(chosen or "default"), profile)
    cached = _AGENT_CACHE.get(key)
    if cached is not None:
        return cached
    agent = build_agent(settings, model=chosen, profile=profile)
    _AGENT_CACHE[key] = agent
    return agent


def build_deps(
    settings: Settings,
    with_scheduler: bool = True,
    google: Any = None,
    images: Any = None,
    camera: Any = None,
    vision: Any = None,
    scout: Any = None,
) -> AgentDeps:
    """بيجهز كل اللي الأدوات محتاجاه.

    google و images بيتحقنوا في وضع التجربة والاختبارات (StubGoogle / StubImages)،
    وبيتبنوا الحقيقيين لو محدش حقن حاجة.
    """
    settings.ensure_dirs()
    db = Database(settings.db_path)
    db.init()
    memory = MemoryStore(settings.memory_dir)
    memory.init()
    self_model = SelfModel(settings.self_dir)
    self_model.init()
    promises = PromiseLedger(db, settings)
    owner_voice = OwnerVoice(settings.repo_root, settings.self_dir)
    scheduler = JobScheduler(settings, db) if with_scheduler else None

    if google is None:
        from .google_api import GoogleClient

        google = GoogleClient(settings)
    if images is None:
        from .image_gen import ImageGenerator

        images = ImageGenerator(settings)

    if camera is None:
        from .camera import Camera

        camera = Camera(settings.camera_index, settings.workspace_dir / "camera")
    if vision is None:
        from .vision import VisionEngine

        vision = VisionEngine(settings)

    if scout is None:
        from .scout import Scout

        scout = Scout(settings)

    return AgentDeps(
        settings=settings,
        memory=memory,
        db=db,
        scheduler=scheduler,
        google=google,
        images=images,
        self_model=self_model,
        promises=promises,
        owner_voice=owner_voice,
        camera=camera,
        vision=vision,
        scout=scout,
    )


def default_model(settings: Settings):
    """الموديل الافتراضي: اللي في .env. لو الراوتر مفتوح، أول موديل جاهز من مساراته."""
    from .providers import is_stub, missing_key, provider_available

    if provider_available(settings.model) or is_stub(settings.model):
        return build_model(settings.model, settings.ollama_base_url)

    if settings.router_enabled:
        from .router import Router, RouterError

        try:
            plan = Router(settings, enabled=True).plan("", forced_route="general")
        except RouterError as exc:
            raise ConfigError(str(exc)) from exc
        return build_model(plan.models[0], settings.ollama_base_url)

    raise ConfigError(missing_key(settings.model) or "مفيش موديل جاهز في .env")


def build_agent(settings: Settings, model=None, profile: str = "full") -> Agent[AgentDeps]:
    agent: Agent[AgentDeps] = Agent(
        model if model is not None else default_model(settings),
        deps_type=AgentDeps,
        instructions=build_instructions,
        retries=2,
        tool_timeout=120.0,
        name="kik",
    )
    if profile == "chat":
        from .tools import register_minimal

        register_minimal(agent)
    else:
        register_all(agent)
    return agent

