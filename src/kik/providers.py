"""موديل واحد بيتغير من قيمة واحدة في .env.

    AGENT_MODEL=google:gemini-flash-latest
    AGENT_MODEL=openai:gpt-4o-mini
    AGENT_MODEL=anthropic:claude-sonnet-4-5
    AGENT_MODEL=ollama:qwen2.5:7b
    AGENT_MODEL=openrouter:meta/muse-spark-open
    AGENT_MODEL=together:meta/muse-spark-open
    AGENT_MODEL=stub

openrouter و together بيشتغلوا على واجهة متوافقة مع OpenAI، فالموديل والمعرّف
وعنوان الـAPI كلهم من الإعدادات مش من الكود: تغيير المزود = تغيير سطر في .env.
"""
from __future__ import annotations

import os
from typing import Any

from .config import ConfigError

STUB_PREFIX = "stub"

# البروفايدر -> أسماء المتغيرات اللي ممكن يكون المفتاح فيها
PROVIDER_KEYS: dict[str, tuple[str, ...]] = {
    "google": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "openai": ("OPENAI_API_KEY",),
    "anthropic": ("ANTHROPIC_API_KEY",),
    "deepseek": ("DEEPSEEK_API_KEY",),
    "openrouter": ("OPENROUTER_API_KEY",),
    "together": ("TOGETHER_API_KEY",),
}

KEY_URLS = {
    "google": "https://aistudio.google.com/apikey",
    "openai": "https://platform.openai.com/api-keys",
    "anthropic": "https://console.anthropic.com/settings/keys",
    "deepseek": "https://platform.deepseek.com/api_keys",
    "openrouter": "https://openrouter.ai/settings/keys",
    "together": "https://api.together.ai/settings/api-keys",
}

# المزودين اللي بيشتغلوا على واجهة متوافقة مع OpenAI: العنوان من .env.
OPENAI_COMPATIBLE = ("openrouter", "together")
DEFAULT_BASE_URLS = {
    "openrouter": "https://openrouter.ai/api/v1",
    "together": "https://api.together.xyz/v1",
}
BASE_URL_ENV = {
    "openrouter": "OPENROUTER_BASE_URL",
    "together": "TOGETHER_BASE_URL",
}

# أسعار المزود لكل مليون توكِن (دولار): (داخل، خارج، قراءة كاش).
# المصدر: صفحات الموديل عند المزود. الأسعار بتتغير، فبنعرضها مش بنحسبها في السعر النهائي.
PRICES: dict[str, tuple[float, float, float]] = {
    "meta/muse-spark-open": (1.25, 4.25, 0.15),
}


def base_url_of(provider: str) -> str:
    """عنوان الـAPI للمزود: من .env لو موجود، وإلا الافتراضي المعروف."""
    name = (provider or "").strip().lower()
    raw = (os.getenv(BASE_URL_ENV.get(name, ""), "") or "").strip()
    return raw or DEFAULT_BASE_URLS.get(name, "")


def price_of(model_name: str) -> tuple[float, float, float] | None:
    name = (model_name or "").split(":", 1)[-1].strip()
    return PRICES.get(name)


def format_price(model_name: str) -> str:
    """سطر سعر مقروء للموديل، أو نص فاضي لو السعر مش معروف."""
    price = price_of(model_name)
    if price is None:
        return ""
    inside, outside, cached = price
    return f"{inside:g}$ داخل · {outside:g}$ خارج · {cached:g}$ كاش (لكل مليون توكِن)"


def provider_of(model_name: str) -> str:
    """'google:gemini-flash-latest' -> 'google'"""
    name = (model_name or "").strip()
    if not name:
        return STUB_PREFIX
    if name.startswith(STUB_PREFIX):
        return STUB_PREFIX
    if ":" not in name:
        return "unknown"
    return name.split(":", 1)[0]


def is_stub(model_name: str) -> bool:
    return provider_of(model_name).startswith(STUB_PREFIX)


def missing_key(model_name: str) -> str | None:
    """بيرجع رسالة عربية لو المفتاح ناقص، أو None لو تمام."""
    provider = provider_of(model_name)
    if is_stub(model_name):
        return None
    base = provider.split("-", 1)[0]
    if base == "ollama":
        return None
    keys = PROVIDER_KEYS.get(base)
    if keys is None:
        # بروفايدر مش في القايمة: نسيب Pydantic AI يقول المشكلة بنفسه
        return None
    if any(os.getenv(key, "").strip() for key in keys):
        return None
    url = KEY_URLS.get(base, "")
    return (
        f"الموديل '{model_name}' محتاج مفتاح. حط {keys[0]} في .env"
        + (f" (هاته من {url})" if url else "")
    )


def _openai_compatible(name: str, provider: str, base_urls: dict[str, str] | None = None) -> Any:
    """موديل على واجهة متوافقة مع OpenAI: العنوان والمفتاح من الإعدادات."""
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    base = (base_urls or {}).get(provider) or base_url_of(provider)
    key = ""
    for variable in PROVIDER_KEYS.get(provider, ()):
        key = (os.getenv(variable, "") or "").strip()
        if key:
            break
    model_id = name.split(":", 1)[1]
    try:
        return OpenAIChatModel(model_id, provider=OpenAIProvider(base_url=base, api_key=key))
    except Exception as exc:  # noqa: BLE001 - بنحوّلها لرسالة مفهومة
        raise ConfigError(f"مش قادر أجهز الموديل '{name}' على {base}: {exc}") from exc


def build_model(
    model_name: str,
    ollama_base_url: str = "http://localhost:11434/v1",
    base_urls: dict[str, str] | None = None,
) -> Any:
    """يرجع موديل جاهز لـ Pydantic AI."""
    name = (model_name or "").strip() or STUB_PREFIX

    if is_stub(name):
        from .dryrun import scripted_model

        return scripted_model()

    problem = missing_key(name)
    if problem:
        raise ConfigError(problem)

    provider = provider_of(name)
    if provider in OPENAI_COMPATIBLE:
        return _openai_compatible(name, provider, base_urls)

    if provider == "ollama":
        os.environ.setdefault("OLLAMA_BASE_URL", ollama_base_url)

    from pydantic_ai.models import infer_model

    try:
        return infer_model(name)
    except Exception as exc:  # noqa: BLE001 - بنحوّلها لرسالة مفهومة
        raise ConfigError(
            f"مش قادر أجهز الموديل '{name}': {exc}\n"
            "الصيغة الصح: google:اسم-الموديل | openai:اسم-الموديل | "
            "anthropic:اسم-الموديل | ollama:اسم-الموديل | stub"
        ) from exc


def provider_available(model_name: str) -> bool:
    """الموديل ده ينفع يتستخدم دلوقتي؟ (المفتاح موجود أو مش محتاج مفتاح)"""
    name = (model_name or "").strip()
    if not name:
        return False
    if is_stub(name):
        return True
    base = provider_of(name).split("-", 1)[0]
    if base == "ollama":
        return True
    keys = PROVIDER_KEYS.get(base)
    if keys is None:
        return False
    return any(os.getenv(key, "").strip() for key in keys)


def describe(model_name: str) -> str:
    """سطر قصير يتطبع في doctor."""
    provider = provider_of(model_name)
    if is_stub(model_name):
        return "stub (موديل وهمي للاختبار، من غير مفتاح ولا نت)"
    line = f"{model_name} (بروفايدر: {provider})"
    price = format_price(model_name)
    return f"{line} — {price}" if price else line
