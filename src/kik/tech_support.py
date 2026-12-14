"""وضع الدعم الفني: سبب المشكلة، وخطوات مرقّمة لنظامه بالظبط، ومصدر رسمي.

الفكرة إن الحاجات اللي بتوجع لو غلطت مش سايبينها للموديل لوحده:
1. **النظام والإصدار**: بنسجّل اللي صاحبك قاله (ويندوز 11، كالي 2024.4، أندرويد 14…)
   وبنكتشف نظام اللابتوب اللي شغال عليه. لو مش معروف، بنسأله بدل ما نخمّن.
2. **الأوامر الخطيرة**: أي أمر بيمسح أو يبوّظ بيانات بيتحطله تحذير مكتوب
   بالخطر بعينه قبل ما يتنفّذ. ده فحص بالكود، مش رجاء للموديل.
3. **المصدر**: الرد لازم يقول مصدره، والأفضل الرسمي (دعم مايكروسوفت، توثيق
   كالي/أوبونتو، دعم آبل/جوجل، صفحات المشروع نفسه).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SYSTEMS = {
    "windows": "ويندوز",
    "kali": "كالي لينكس",
    "linux": "لينكس",
    "macos": "ماك",
    "android": "أندرويد",
    "ios": "آيفون/آيباد",
}

OFFICIAL_DOMAINS = (
    "support.microsoft.com",
    "learn.microsoft.com",
    "docs.microsoft.com",
    "answers.microsoft.com",
    "kali.org",
    "docs.kali.org",
    "ubuntu.com",
    "help.ubuntu.com",
    "wiki.archlinux.org",
    "man7.org",
    "support.apple.com",
    "developer.apple.com",
    "support.google.com",
    "developer.android.com",
    "source.android.com",
    "docs.python.org",
    "docs.docker.com",
    "git-scm.com",
    "nodejs.org",
    "npmjs.com",
    "pypi.org",
    "python.org",
    "mozilla.org",
    "support.mozilla.org",
)

# (نمط، الخطر بعينه) — الفحص ده بيشتغل على أي رد فيه أوامر
DANGEROUS = (
    (r"\brm\s+-[a-zA-Z]*[rf][a-zA-Z]*\s+(/|/\*|~|\$HOME)(\s|$)", "بيمسح مجلد النظام أو بيت المستخدم بالكامل"),
    (r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f?\s+/(etc|usr|bin|var|boot|lib)\b", "بيمسح مجلدات النظام الأساسية"),
    (r"\bmkfs(\.\w+)?\b", "بيعيد تهيئة قسم كامل، وكل اللي عليه بيروح"),
    (r"\bdd\s+if=.*of=/dev/(sd|nvme|disk)", "بيكتب خام على القرص، وبيمسح كل حاجة عليه"),
    (r"\b(diskpart|fdisk|parted|gdisk)\b", "بيعدّل جداول الأقسام، والغلط فيه بيضيّع القرص"),
    (r"\bformat\s+[a-zA-Z]:", "بيفرمت السواقة، وكل الملفات عليها بتروح"),
    (r"\bdel\s+/[fsq]", "بيمسح ملفات نهائي من غير سلة محذوفات"),
    (r"\brmdir\s+/s\b", "بيمسح مجلد بكل اللي جواه"),
    (r"\b(reg\s+delete|regedit)\b", "بيعدّل الريجستري، والتعديل الغلط بيكسر النظام"),
    (r"\bbcdedit\b", "بيعدّل إعدادات الإقلاع، والغلط فيه بيمنع الجهاز من التشغيل"),
    (r"\bcipher\s+/w\b", "بيكتب فوق المساحة الفاضية عشان يمسح آثار ملفات مشفّرة"),
    (r"\btakeown\b|\bicacls\b.*\bgrant\b", "بيغيّر صلاحيات ملفات النظام"),
    (r"\bchmod\s+-R\s+777\s+/", "بيفتح صلاحيات كل النظام، وده ثغرة أمنية"),
    (r"\bchown\s+-R\s+.*\s+/(\s|$)", "بيغيّر مالك ملفات النظام"),
    (r"\bshutdown\b|\breboot\b", "بيقفل أو يعيد تشغيل الجهاز"),
    (r"\bgit\s+reset\s+--hard\b", "بيرمي أي تعديل مش متسجل في المشروع"),
    (r"\bgit\s+clean\s+-[a-zA-Z]*[fd]", "بيمسح ملفات مش متتبعة في المشروع نهائي"),
    (r"\bdrop\s+(database|table)\b", "بيمسح قاعدة بيانات أو جدول بكل اللي فيه"),
    (r"\btruncate\s+table\b", "بيفضي جدول بكل بياناته"),
    (r"\b(sudo\s+)?apt(-get)?\s+(remove|purge)\b.*--purge\b", "بيشيل باكدجات وإعداداتها"),
    (r"\b(pip|npm)\s+uninstall\b", "بيشيل باكدج، وممكن يكسر حاجة بتعتمد عليه"),
    (r">\s*/dev/sd[a-z]\b", "بيكتب على القرص مباشرة، وده بيمسح اللي عليه"),
    (r"\bwipefs\b|\bblkdiscard\b|\bshred\b", "بيمسح بيانات القرص نهائي"),
    (r"\breset\s+this\s+pc\b|\bfactory\s+reset\b", "بيرجّع الجهاز لحالة المصنع ويمسح كل حاجة"),
    (r"\berase\s+all\s+content\b", "بيمسح كل محتوى الجهاز"),
)

# أوامر/علامات بتختلف من نظام لنظام: لو في الرد ومانعرفش نظامه، بنسأله
OS_SPECIFIC = (
    (r"\b(winget|choco|powershell|Get-|Set-|\\\\)\b", "windows"),
    (r"\b(apt|apt-get|dpkg|systemctl|bash|sudo)\b", "linux"),
    (r"\b(brew|launchctl|/Applications)\b", "macos"),
    (r"\b(adb|fastboot|play store)\b", "android"),
    (r"\b(xcode|testflight)\b", "ios"),
)

URL_RE = re.compile(r"https?://[^\s)\]>\"']+")

COMMAND_RE = re.compile(
    r"\b(sudo|apt|apt-get|dpkg|snap|flatpak|winget|choco|scoop|brew|pip3?|npm|yarn|"
    r"pnpm|git|systemctl|service|docker|powershell|pwsh|reg\s+add|diskpart|curl|wget|"
    r"python3?\s+-m|node|java|javac|gcc|make\s+install|\./configure|"
    r"\./\w+\.sh|\w+\.msi|\w+\.dmg|\w+\.apk)\b",
    re.IGNORECASE,
)


def has_commands(text: str) -> bool:
    """فيه أوامر تتشغّل في تيرمنال/برومبت؟ (مش لازم تكون في أول السطر)"""
    return bool(COMMAND_RE.search(text or ""))


@dataclass
class Platform:
    system: str = ""
    version: str = ""
    device: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def known(self) -> bool:
        return bool(self.system)

    @property
    def label(self) -> str:
        if not self.system:
            return "مش معروف"
        name = SYSTEMS.get(self.system, self.system)
        bits = [name]
        if self.version:
            bits.append(self.version)
        if self.device:
            bits.append(f"({self.device})")
        return " ".join(bits)


def platform_path(settings: Any) -> Path:
    return Path(getattr(settings, "data_dir", ".")) / "tech" / "platform.json"


def load_platform(settings: Any) -> Platform:
    path = platform_path(settings)
    if not path.exists():
        return Platform()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return Platform()
    return Platform(
        system=str(raw.get("system", "")),
        version=str(raw.get("version", "")),
        device=str(raw.get("device", "")),
        extra=raw.get("extra", {}) or {},
    )


def save_platform(settings: Any, platform: Platform) -> Path:
    path = platform_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "system": platform.system,
                "version": platform.version,
                "device": platform.device,
                "extra": platform.extra,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return path


SYSTEM_ALIASES = {
    "ويندوز": "windows",
    "windows": "windows",
    "win": "windows",
    "win10": "windows",
    "win11": "windows",
    "كالي": "kali",
    "kali": "kali",
    "لينكس": "linux",
    "linux": "linux",
    "ubuntu": "linux",
    "أوبونتو": "linux",
    "ماك": "macos",
    "mac": "macos",
    "macos": "macos",
    "macbook": "macos",
    "أندرويد": "android",
    "اندرويد": "android",
    "android": "android",
    "آيفون": "ios",
    "ايفون": "ios",
    "iphone": "ios",
    "ios": "ios",
    "ipad": "ios",
    "آيباد": "ios",
}


def normalize_system(raw: str) -> str:
    key = (raw or "").strip().lower()
    if key in SYSTEM_ALIASES:
        return SYSTEM_ALIASES[key]
    for alias, system in SYSTEM_ALIASES.items():
        if alias and alias in key:
            return system
    return key if key in SYSTEMS else ""


def record_platform(settings: Any, system: str, version: str = "", device: str = "") -> Platform:
    """يسجّل نظام صاحبك زي ما قاله بالظبط."""
    clean_system = normalize_system(system)
    if not clean_system:
        raise ValueError(f"نظام مش معروف: {system}")
    platform = load_platform(settings)
    platform.system = clean_system
    if version:
        platform.version = version.strip()
    if device:
        platform.device = device.strip()
    save_platform(settings, platform)
    return platform


def laptop_platform() -> Platform:
    """نظام الجهاز اللي الوكيل شغال عليه (بيتكتشف، مش تخمين)."""
    from .platform_support import detect

    info = detect()
    system = "kali" if info.is_kali else info.system
    return Platform(system=system, version=info.release, device="اللابتوب اللي شغال عليه")


def known_platforms(settings: Any) -> str:
    """وصف قصير لكل اللي عارفينه، للموديل وللرد."""
    recorded = load_platform(settings)
    laptop = laptop_platform()
    lines = [f"- اللابتوب اللي أنا شغال عليه: {laptop.label}"]
    if recorded.known:
        lines.append(f"- الجهاز اللي صاحبك قال عليه: {recorded.label}")
    else:
        lines.append("- جهاز صاحبك التاني: مش معروف (لسه ماسألناش)")
    return "\n".join(lines)


def platform_needed(question: str, settings: Any) -> tuple[bool, str]:
    """السؤال ده محتاج نعرف نظامه؟ لو أيوه ومش عارفين، بنسأله."""
    text = question or ""
    os_specific = any(re.search(pattern, text, re.IGNORECASE) for pattern, _ in OS_SPECIFIC)
    keywords = ("سطّب", "تسطيب", "install", "error", "خطأ", "مش شغال", "مابيشتغلش",
                "أمر", "command", "terminal", "تيرمنال", "برنامج", "تطبيق", "update", "تحديث")
    looks_technical = os_specific or any(word in text.lower() for word in keywords)
    if not looks_technical:
        return False, ""
    recorded = load_platform(settings)
    if recorded.known:
        return False, ""
    return True, (
        "لازم تسأله قبل ما تدي خطوات: إنت على إيه بالظبط؟ "
        "(ويندوز 10 ولا 11، كالي/أوبونتو، ماك، أندرويد، آيفون) وإصداره إيه. "
        "الخطوات بتختلف، والتخمين هنا بيوجع."
    )


def find_dangerous(text: str) -> list[tuple[str, str]]:
    """بيرجع (الأمر زي ما هو في النص، الخطر) لكل أمر خطير في الرد."""
    found: list[tuple[str, str]] = []
    for pattern, risk in DANGEROUS:
        for match in re.finditer(pattern, text or "", re.IGNORECASE):
            found.append((match.group(0).strip(), risk))
    return found


def has_warning(text: str) -> bool:
    return any(
        word in (text or "")
        for word in ("تحذير", "⚠️", "خد نسخة احتياطية", "خد باك أب", "بياناتك هتتمسح")
    )


def source_lines(text: str) -> list[str]:
    return URL_RE.findall(text or "")


def official_sources(text: str) -> list[str]:
    out = []
    for url in source_lines(text):
        lowered = url.lower()
        if any(domain in lowered for domain in OFFICIAL_DOMAINS):
            out.append(url)
    return out


def guard(text: str, settings: Any = None) -> str:
    """تحذير مكتوب قبل أي أمر خطر، وسؤال نظام لو الرد كله أوامر ومش عارفينه.

    ده بيكمل الرد، مش بيمنع الموديل من حاجة: بنحط الخطر بعينه قبل الأمر.
    """
    body = text or ""
    additions: list[str] = []

    risky = find_dangerous(body)
    if risky and not has_warning(body):
        lines = ["⚠️ تحذير قبل ما تشغّل أي أمر من دول:"]
        seen: set[str] = set()
        for command, risk in risky:
            if command in seen:
                continue
            seen.add(command)
            lines.append(f"- `{command}` — {risk}")
        lines.append(
            "خد نسخة احتياطية من الملفات المهمة الأول، واقرا الأمر حرف بحرف قبل الـEnter. "
            "ولو مش متأكد، اسألني أشرحلك هو بيعمل إيه بالظبط."
        )
        additions.append("\n".join(lines))

    if settings is not None and (risky or has_commands(body)):
        recorded = load_platform(settings)
        systems = {
            system
            for pattern, system in OS_SPECIFIC
            if re.search(pattern, body, re.IGNORECASE)
        }
        if systems and not recorded.known:
            additions.append(
                "⚠️ الأوامر دي خاصة بنظام معين، وأنا مش متأكد إنت على إيه. "
                "قولي نظامك وإصداره (مثلاً: ويندوز 11 أو كالي 2024.4) وأنا أظبط الخطوات عليه."
            )

    if not additions:
        return body
    return body + "\n\n" + "\n\n".join(additions)


def review(text: str, settings: Any = None) -> dict[str, Any]:
    """فحص الرد قبل ما يتبعت: أوامر خطيرة، نظام مش معروف، ومصدر رسمي."""
    risky = find_dangerous(text)
    return {
        "risky": risky,
        "warned": has_warning(text),
        "needs_platform": settings is not None
        and not load_platform(settings).known
        and any(re.search(p, text, re.IGNORECASE) for p, _ in OS_SPECIFIC),
        "sources": source_lines(text),
        "official": official_sources(text),
        "has_commands": has_commands(text),
    }


def explain_prompt() -> str:
    """قواعد الرد في وضع الدعم الفني، بتتحط في البرومبت."""
    return """## وضع الدعم الفني (لما يبعت خطأ أو يسأل عن برنامج)
1. **السبب الأول**: اشرح السبب في سطرين، بلغته وبساطة. لو مش متأكد من السبب،
   قول "مش متأكد" واذكر الاحتمالين، ومتدّعيش اليقين.
2. **الخطوات**: خطوات مرقّمة لنظامه وإصداره بالظبط (ويندوز 11 ≠ ويندوز 10،
   كالي ≠ أوبونتو). كل خطوة فيها الأمر أو المكان اللي يدوس عليه.
3. **لو مش عارف نظامه**: اسأله الأول (نظام إيه وإصدار كام) قبل أي خطوة،
   لأن الخطوات بتختلف. متخمّنش.
4. **أي أمر خطير**: قبل ما تكتب أمر بيمسح أو يفرمت أو يعدّل إعدادات إقلاع أو
   ريجستري، اكتب تحذير صريح بالخطر بعينه ("ده هيمسح مجلد كذا نهائي")،
   وقول له ياخد نسخة احتياطية. ممنوع تدّي أمر تدميري من غير التحذير ده.
5. **المصدر**: قول جبت الحل منين. الأفضل الرسمي: دعم مايكروسوفت، توثيق كالي/
   أوبونتو، دعم آبل/جوجل، أو صفحة البرنامج نفسه. لو مفيش نت، قول إنك مش
   متأكد وإن الحل من معرفتك، واقترح تدوير على التوثيق الرسمي لما النت يرجع.
6. **البرامج**: لو سأل "البرنامج ده بيعمل إيه" — اشرح وظيفته في سطرين،
   وإزاي بيتسطّب على نظامه، ومحتاج إيه (إصدار بايثون، مساحة، صلاحيات،
   إنترنت، تعريفات). ولو فيه بديل أبسط، قوله.
7. **لو الخطأ مش واضح** (صورة مبهمة أو رسالة مقطوعة): اطلب منه نسخة نصية من
   الرسالة أو صورة أوضح، بدل ما تخمّن."""
