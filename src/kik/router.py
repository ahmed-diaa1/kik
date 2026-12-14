"""راوتر الموديلات: كل نوع شغل بيروح لموديل، ولو وقع بيدور على بديل.

الإعداد في `routes.json` (تقدر تعدله بإيدك). أي بروفايدر مفتاحه مش موجود
بيتخطى تلقائيًا، فالوكيل بيشتغل بالمفاتيح اللي عندك بس.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from .config import Settings
from .providers import build_model, is_stub, missing_key, provider_available

log = logging.getLogger("kik.router")

ROUTE_NAMES = ("writing", "general", "long", "code")
DEFAULT_ROUTE = "general"

# الافتراضي لو مفيش routes.json. عدّله من الملف، مش من هنا.
DEFAULT_ROUTES: dict[str, dict[str, Any]] = {
    "writing": {
        "model": "anthropic:claude-sonnet-4-5",
        "fallback": ["openai:gpt-4o-mini", "google:gemini-flash-latest"],
    },
    "general": {
        "model": "google:gemini-flash-latest",
        "fallback": ["openai:gpt-4o-mini", "deepseek:deepseek-chat"],
    },
    "long": {
        "model": "google:gemini-flash-latest",
        "fallback": ["deepseek:deepseek-chat", "openai:gpt-4o-mini"],
    },
    "code": {
        "model": "deepseek:deepseek-chat",
        "fallback": ["openai:gpt-4o-mini", "google:gemini-flash-latest"],
    },
}

CODE_WORDS = (
    "كود",
    "برمجة",
    "دالة",
    "فانكشن",
    "ايرور",
    "خطأ",
    "باج",
    "سكريبت",
    "استعلام",
    "ترميم",
    "python",
    "code",
    "bug",
    "traceback",
    "refactor",
    "debug",
    "sql",
    "regex",
)
LONG_WORDS = (
    "لخص",
    "تلخيص",
    "ملخص",
    "اقرا",
    "حلل",
    "قارن",
    "summary",
    "summarize",
    "compare",
    "translate",
    "ترجم",
)
WRITING_WORDS = (
    "اكتب",
    "مقال",
    "تقرير",
    "بوست",
    "رسالة",
    "خطاب",
    "سيرة",
    "صياغة",
    "essay",
    "report",
    "draft",
    "resume",
    "cv",
)

ROUTE_PREFIX = re.compile(r"^#(writing|general|long|code)\b\s*", re.IGNORECASE)


class RouterError(RuntimeError):
    """مفيش أي موديل ينفع يتستخدم، أو كل السلسلة وقعت."""


@dataclass
class RoutePlan:
    route: str
    reason: str
    models: list[str] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)

    def describe(self, show_reason: bool = True) -> str:
        chain = " -> ".join(self.models) if self.models else "(مفيش)"
        text = f"{self.route}: {chain}"
        if show_reason:
            text += f"\n  السبب: {self.reason}"
        if self.skipped:
            text += "\n  اتخطى: " + "، ".join(name for name, _ in self.skipped)
        return text


def split_route(text: str) -> tuple[str | None, str]:
    """لو الرسالة بتبدأ بـ #writing مثلاً، بنشيلها ونرجع المسار."""
    raw = text or ""
    match = ROUTE_PREFIX.match(raw.lstrip())
    if not match:
        return None, raw
    return match.group(1).lower(), raw.lstrip()[match.end() :]


def classify(text: str, forced: str | None = None) -> tuple[str, str]:
    """بيحدد المسار من نص الرسالة. قواعد بسيطة ومفهومة، مش موديل بيحكم."""
    if forced:
        return forced.lower(), "انت حددت المسار بنفسك"
    body = (text or "").strip().lower()
    if not body:
        return DEFAULT_ROUTE, "رسالة فاضية"
    if len(body) > 4000:
        return "long", f"النص طويل ({len(body)} حرف)"
    if any(word in body for word in CODE_WORDS):
        return "code", "فيه كلام عن كود"
    if any(word in body for word in LONG_WORDS):
        return "long", "طلب تلخيص/تحليل حاجة"
    if any(word in body for word in WRITING_WORDS) or len(body) > 800:
        return "writing", "طلب كتابة"
    return DEFAULT_ROUTE, "محادثة عادية"


def load_routes(path) -> tuple[dict[str, dict[str, Any]], str]:
    """بيقرا routes.json. بيرجع (المسارات, رسالة خطأ لو فيه مشكلة)."""
    from pathlib import Path

    file = Path(path)
    if not file.exists():
        return dict(DEFAULT_ROUTES), ""
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return dict(DEFAULT_ROUTES), f"routes.json مش مقروء ({exc})، هنستخدم الافتراضي"

    routes = data.get("routes") if isinstance(data, dict) else None
    if not isinstance(routes, dict) or not routes:
        return dict(DEFAULT_ROUTES), "routes.json مفيهوش routes، هنستخدم الافتراضي"

    clean: dict[str, dict[str, Any]] = {}
    for name, spec in routes.items():
        if not isinstance(spec, dict) or not isinstance(spec.get("model"), str):
            continue
        fallback = [item for item in (spec.get("fallback") or []) if isinstance(item, str)]
        clean[name.lower()] = {"model": spec["model"], "fallback": fallback}
    if not clean:
        return dict(DEFAULT_ROUTES), "routes.json مفيهوش مسار سليم، هنستخدم الافتراضي"
    return clean, ""


class Router:
    def __init__(
        self,
        settings: Settings,
        config_path=None,
        builder: Callable[[str], Any] | None = None,
        available: Callable[[str], bool] | None = None,
        routes: dict[str, dict[str, Any]] | None = None,
        enabled: bool | None = None,
    ):
        self.settings = settings
        self.enabled = settings.router_enabled if enabled is None else bool(enabled)
        self.config_path = config_path or settings.routes_path
        if routes:
            self.routes, self.load_error = dict(routes), ""
        else:
            self.routes, self.load_error = load_routes(self.config_path)
        self._builder = builder or self._default_builder
        self._available = available or provider_available
        self._cache: dict[str, Any] = {}

    # ---------- بناء الموديلات ----------
    def _default_builder(self, model_name: str):
        return build_model(model_name, self.settings.ollama_base_url)

    def build(self, model_name: str):
        if model_name not in self._cache:
            self._cache[model_name] = self._builder(model_name)
        return self._cache[model_name]

    # ---------- التخطيط ----------
    def plan(self, text: str, forced_route: str | None = None) -> RoutePlan:
        if not self.enabled:
            return self._single_model_plan()

        route, reason = classify(text, forced_route)
        spec = self.routes.get(route) or self.routes.get(DEFAULT_ROUTE) or {}
        chain: list[str] = []
        if spec.get("model"):
            chain.append(spec["model"])
        chain.extend(spec.get("fallback") or [])
        # آخر خط: أي موديل أساسي في مسار تاني، عشان مايتقفلش لوحده
        chain.extend(item["model"] for item in self.routes.values() if item.get("model"))

        models: list[str] = []
        skipped: list[tuple[str, str]] = []
        for name in chain:
            if not name or name in models or any(name == skip[0] for skip in skipped):
                continue
            if self._available(name):
                models.append(name)
            else:
                skipped.append((name, missing_key(name) or "المفتاح مش موجود"))

        if not models:
            if is_stub(self.settings.model):
                models = ["stub"]
            else:
                raise RouterError(
                    "مفيش أي موديل جاهز. حط مفتاح واحد على الأقل في .env "
                    "(GEMINI_API_KEY أو OPENAI_API_KEY أو ANTHROPIC_API_KEY أو "
                    "DEEPSEEK_API_KEY)، أو شغّل Ollama."
                )
        return RoutePlan(route=route, reason=reason, models=models, skipped=skipped)

    def _single_model_plan(self) -> RoutePlan:
        """الوضع الافتراضي: موديل واحد، من غير توزيع ولا بدائل."""
        name = self.settings.model
        if not self._available(name):
            if is_stub(self.settings.model):
                return RoutePlan("single", "الراوتر مقفول، موديل واحد", ["stub"], [])
            raise RouterError(
                f"الموديل '{name}' محتاج مفتاح. حط المفتاح بتاعه في .env، "
                "أو شغّل Ollama، أو فعّل الراوتر (ROUTER_ENABLED=true) لو عايز بدائل."
            )
        return RoutePlan("single", "الراوتر مقفول، موديل واحد", [name], [])

    # ---------- عرض ----------
    def table(self) -> str:
        lines = []
        if not self.enabled:
            lines.append(
                "الراوتر مقفول (ROUTER_ENABLED=false): كل حاجة بتروح على "
                f"{self.settings.model}. فعّله لو عايز توزيع مهام وبدائل."
            )
        if is_stub(self.settings.model):
            lines.append(
                "(الموديل في .env هو stub، فالراوتر بيبعت كل حاجة عليه. "
                "حط مفتاح بروفايدر عشان المسارات تشتغل بجد.)"
            )
        if self.load_error:
            lines.append(f"(!) {self.load_error}")
        for name in ROUTE_NAMES:
            spec = self.routes.get(name)
            if not spec:
                continue
            try:
                plan = self.plan("", forced_route=name)
                lines.append(plan.describe(show_reason=False))
            except RouterError as exc:
                lines.append(f"{name}: مش جاهز ({exc})")
        for name, spec in self.routes.items():
            if name not in ROUTE_NAMES:
                lines.append(f"{name} (مسار زيادة): {spec['model']}")
        return "\n".join(lines)
