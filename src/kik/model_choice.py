"""مين اللي بيرد: موديل سحابي ولا محلي، وإزاي صاحبه يعرف.

القاعدة: لو النت قاطع أو المفتاح مش موجود، بنجرّب الموديل المحلي (Ollama)
بدل ما نقعد نستنى أو نفشل في السكات. ولو مفيش ولا واحد، بنقولها صريحة.

`MODEL_PREFERENCE`:
    auto   (الافتراضي) السحابي لو متاح، وإلا المحلي
    local  المحلي الأول دايمًا (يشتغل أوفلاين)
    cloud  السحابي الأول، والمحلي بديل لو النت قطع
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .offline import is_online, local_model_ready
from .providers import is_stub, provider_available

LOCAL_PREFIX = "ollama:"


class OfflineError(RuntimeError):
    """مفيش موديل يشتغل دلوقتي (لا محلي ولا سحابي)."""


@dataclass(frozen=True)
class ModelChoice:
    model: str
    label: str
    local: bool
    note: str = ""
    forced: bool = False


def is_local(model_name: str) -> bool:
    return (model_name or "").strip().lower().startswith(LOCAL_PREFIX)


def local_model_name(settings: Any) -> str:
    """لابتوب ضعيف = موديل أصغر. الاسم بيتحدد من .env."""
    if getattr(settings, "weak_laptop", False):
        return getattr(settings, "local_model_small", "ollama:qwen2.5:1.5b")
    return getattr(settings, "local_model", "ollama:qwen2.5:3b")


def label_for(model_name: str, settings: Any = None) -> str:
    """سطر قصير يتطبع مع كل رد: مين رد، محلي ولا سحابي."""
    name = (model_name or "").strip()
    if not name:
        return "موديل غير معروف"
    if is_stub(name):
        return "stub (موديل وهمي للاختبار)"
    if is_local(name):
        short = name.split(":", 1)[-1]
        return f"{short} (محلي، شغال من غير نت)"
    return f"{name} (سحابي)"


def choose(
    settings: Any,
    online: bool | None = None,
    local_ready: bool | None = None,
) -> ModelChoice:
    """بيختار موديل للدور الجاي. بيرمي OfflineError لو مفيش حاجة شغالة."""
    cloud = (getattr(settings, "model", "") or "").strip()
    if is_stub(cloud):
        return ModelChoice(cloud, label_for(cloud), local=False, note="")

    pref = (getattr(settings, "model_preference", "auto") or "auto").strip().lower()
    if pref not in {"auto", "local", "cloud"}:
        pref = "auto"

    online_now = is_online(settings).online if online is None else bool(online)
    local = local_model_name(settings)
    if local_ready is None:
        local_ok, local_note = local_model_ready(settings)
    else:
        local_ok, local_note = bool(local_ready), ""
    cloud_ok = provider_available(cloud) and online_now

    if pref == "local":
        if local_ok:
            return ModelChoice(local, label_for(local, settings), True, "زي ما ظبطت: محلي", True)
        if cloud_ok:
            return ModelChoice(
                cloud, label_for(cloud, settings), False, f"المحلي مش شغال ({local_note})، رديت سحابي"
            )
        raise OfflineError(
            "محتاج موديل. شغّل Ollama على الجهاز "
            f"(ollama pull {local.split(':', 1)[-1]}) عشان يشتغل من غير نت."
        )

    if pref == "cloud":
        if cloud_ok:
            return ModelChoice(cloud, label_for(cloud, settings), False, "")
        if local_ok:
            return ModelChoice(
                local,
                label_for(local, settings),
                True,
                "مفيش نت أو مفتاح، فاشتغلت على المحلي (جودة أقل).",
                True,
            )
        raise OfflineError(
            "محتاج نت أو مفتاح للموديل السحابي، ومفيش موديل محلي شغال. "
            f"إما وصّل النت، أو شغّل Ollama: {local_note}"
        )

    # auto
    if cloud_ok:
        return ModelChoice(cloud, label_for(cloud, settings), False, "")
    if local_ok:
        return ModelChoice(
            local,
            label_for(local, settings),
            True,
            "مفيش نت دلوقتي، فاشتغلت على الموديل المحلي (جودة أقل من السحابي).",
            True,
        )
    raise OfflineError(
        "مفيش نت ومفيش موديل محلي شغال، فمش هخمّن. "
        f"شغّل Ollama ({local}) أو رجّع النت."
    )
