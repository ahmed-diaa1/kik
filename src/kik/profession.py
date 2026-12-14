"""ملف المهنة + قاعدة العمق في الإجابة.

مفيش مهنة مفروضة في الكود: الملف بيتبني وقت التشغيل من كلام صاحب الحساب
(`data/profile/profession.json`). القوالب اللي هنا **أنواع** مهن (هندسة، طب،
محاسبة، تعليم، تطوير، تجارة) من غير أي اسم أو بيانات حد.

قاعدة العمق: لو السؤال في مجاله، الإجابة تبدأ بالجوهر التقني (اللي بيعمله
إيه، ليه، وإزاي) وبعدها التفاصيل، ومش تبدأ بمقدمة تعريفية. التبسيط بيجي
لما هو يطلبه، مش افتراضيًا.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEPTH_MODES = ("deep", "brief", "auto")

# أنواع مهن عامة: مفاتيح بس، من غير أي بيانات شخصية
ARCHETYPES: dict[str, dict[str, Any]] = {
    "engineering": {
        "title": "هندسة",
        "focus": ["الحسابات", "المواصفات", "الأكواد والمعايير", "السلامة"],
        "jargon": ["حمل", "إجهاد", "معامل أمان", "مواصفة"],
    },
    "medicine": {
        "title": "طب/صحة",
        "focus": ["التشخيص التفريقي", "الجرعات", "الأدلة الإرشادية", "المضاعفات"],
        "jargon": ["عَرَض", "تشخيص", "بروتوكول", "تداخل دوائي"],
    },
    "accounting": {
        "title": "محاسبة/مالية",
        "focus": ["القوائم المالية", "الاعتراف بالإيراد", "الضريبة", "التدفق النقدي"],
        "jargon": ["مدين", "دائن", "استحقاق", "إهلاك"],
    },
    "teaching": {
        "title": "تعليم",
        "focus": ["المحتوى", "التقييم", "الفروق الفردية", "الأنشطة"],
        "jargon": ["هدف تعليمي", "تقييم تكويني", "تدرج"],
    },
    "software": {
        "title": "تطوير برمجيات",
        "focus": ["التصميم", "الأداء", "الاختبارات", "الأمان"],
        "jargon": ["تعقيد", "واجهة", "اختبار", "نشر"],
    },
    "trade": {
        "title": "تجارة/بيع",
        "focus": ["الهامش", "المخزون", "العميل", "التسعير"],
        "jargon": ["هامش", "دورة مخزون", "تكلفة ثابتة"],
    },
}


@dataclass
class Profession:
    role: str = ""
    domain: str = ""
    archetype: str = ""
    level: str = ""  # مبتدئ / متوسط / خبير
    tools: list[str] = field(default_factory=list)
    goals: list[str] = field(default_factory=list)

    @property
    def known(self) -> bool:
        return bool(self.role or self.domain or self.archetype)

    def label(self) -> str:
        bits = [self.role or ARCHETYPES.get(self.archetype, {}).get("title", "")]
        if self.domain:
            bits.append(f"({self.domain})")
        if self.level:
            bits.append(f"— {self.level}")
        return " ".join(bit for bit in bits if bit) or "مش معروف"


def profile_path(settings: Any) -> Path:
    return Path(getattr(settings, "data_dir", ".")) / "profile" / "profession.json"


def load(settings: Any) -> Profession:
    path = profile_path(settings)
    if not path.exists():
        return Profession()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return Profession()
    return Profession(
        role=str(raw.get("role", "") or ""),
        domain=str(raw.get("domain", "") or ""),
        archetype=str(raw.get("archetype", "") or ""),
        level=str(raw.get("level", "") or ""),
        tools=[str(item) for item in raw.get("tools", []) or []],
        goals=[str(item) for item in raw.get("goals", []) or []],
    )


def save(settings: Any, profession: Profession) -> Path:
    path = profile_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "role": profession.role,
                "domain": profession.domain,
                "archetype": profession.archetype,
                "level": profession.level,
                "tools": profession.tools,
                "goals": profession.goals,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return path


def update(settings: Any, **fields: Any) -> Profession:
    """يحدّث اللي اتقال بس، ويسيب الباقي زي ما هو."""
    current = load(settings)
    for key in ("role", "domain", "archetype", "level"):
        value = fields.get(key)
        if value:
            setattr(current, key, str(value).strip())
    for key in ("tools", "goals"):
        value = fields.get(key)
        if value:
            items = value if isinstance(value, list) else [part.strip() for part in str(value).split(",")]
            setattr(current, key, [item for item in items if item])
    save(settings, current)
    return current


def depth_mode(settings: Any) -> str:
    mode = (getattr(settings, "answer_depth", "deep") or "deep").strip().lower()
    return mode if mode in DEPTH_MODES else "deep"


def format_profile(settings: Any) -> str:
    profession = load(settings)
    if not profession.known:
        return (
            "معرفش مهنتك لسه. قولي شغلك أو مجالك (ومستواك فيه) وأنا أظبط "
            "طريقة الإجابة عليه: عمق تقني في مجالك، وتبسيط في غيره."
        )
    lines = [f"مهنتك: {profession.label()}"]
    archetype = ARCHETYPES.get(profession.archetype, {})
    if archetype:
        lines.append("التركيز: " + "، ".join(archetype.get("focus", [])))
    if profession.tools:
        lines.append("أدواتك: " + "، ".join(profession.tools))
    if profession.goals:
        lines.append("أهدافك: " + "، ".join(profession.goals))
    lines.append(f"عمق الإجابة: {depth_mode(settings)}")
    return "\n".join(lines)


def depth_rules(settings: Any) -> str:
    """القواعد اللي بتتحط في البرومبت: العمق الأول، والتبسيط عند الطلب."""
    profession = load(settings)
    mode = depth_mode(settings)
    lines = ["## عمق الإجابة (قاعدة صارمة)"]
    if mode == "deep":
        lines.append(
            "- ابدأ بالجوهر: الإجابة أو المعلومة نفسها في أول سطرين، وبعدها السبب "
            "والتفاصيل. ممنوع مقدمة تعريفية أو \"دعنا نتعرف على\"."
        )
        lines.append(
            "- في مجال مهنته: اتكلم بمستوى خبير — مصطلحات المجال زي ما هي، أرقام "
            "ومعايير، وحدود الثقة. متبسّطش من غير ما يطلب."
        )
        lines.append(
            "- في مجال مش بتاعه: اشرح بالتدريج، ومصطلح واحد جديد في المرة، وبمثال "
            "واحد ملموس."
        )
    elif mode == "brief":
        lines.append("- ردود قصيرة: الجواب في سطر، والتفاصيل لو طلب.")
    else:
        lines.append("- العمق حسب السؤال: سؤال تقني في مجاله = عمق، سؤال عام = تبسيط.")

    if profession.known:
        lines.append(f"- مهنته: {profession.label()}.")
        archetype = ARCHETYPES.get(profession.archetype, {})
        if archetype:
            lines.append("- اللي يهمه عادةً في مجالاته: " + "، ".join(archetype.get("focus", [])))
    else:
        lines.append(
            "- مهنته مش معروفة: متفترضش مجال معيّن، واسأله لو الإجابة بتختلف "
            "باختلاف المجال."
        )
    lines.append(
        "- لو السؤال محتاج معرفة متخصصة مش متأكد منها، قول إنك مش متأكد "
        "واقترح المصدر الرسمي بدل التخمين."
    )
    return "\n".join(lines)
