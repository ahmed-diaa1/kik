"""DESIGN.md: ملف واحد بيقول شكل شغل كيك وصوته.

الفورمات من مشروع جوجل المفتوح `design.md` (Apache 2.0): توكنز YAML
(ألوان، خطوط، هوامش، حواف) + نص ماركداون بيشرح ليه القيم دي موجودة.
كيك مش بيبني مواقع، فالفايدة عنده إن كل حاجة بصرية بيطلعها — برومبت صورة،
كارت بوست، PDF، سلايد، صفحة — بتاخد نفس القيم من مكان واحد، وصوت صاحبه
مكتوب في نفس الملف بدل ما يبقى مفرّق في البرومبتات.

الملف بيتقرا من `design/DESIGN.md`، وملف صاحبه في
`data/personal/design/DESIGN.md` بيغلب اللي بيتوزع.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .config import Settings

DESIGN_NAME = "DESIGN.md"
MAX_BODY_CHARS = 20_000
FRONT = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*\n?", re.DOTALL)
YAML_BLOCK = re.compile(r"```ya?ml[ \t]*\n(.*?)```", re.DOTALL)
SECTION = re.compile(r"^##[ \t]+(.+?)[ \t]*$", re.MULTILINE)
HEX = re.compile(r"^#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
REF = re.compile(r"^\{([^{}]+)\}$")
TOP_KEYS = {
    "version",
    "name",
    "description",
    "omitted",
    "colors",
    "typography",
    "rounded",
    "spacing",
    "motion",
    "components",
}
VOICE_TITLES = ("voice & content strategy", "voice & content", "voice", "الصوت والمحتوى")
OVERVIEW_TITLES = ("overview", "brand & style", "نظرة عامة")


class DesignError(ValueError):
    pass


@dataclass
class Finding:
    severity: str  # error | warning | info
    path: str
    message: str

    def line(self) -> str:
        return f"[{self.severity}] {self.path}: {self.message}"


@dataclass
class Design:
    name: str
    tokens: dict
    sections: list[tuple[str, str]] = field(default_factory=list)
    path: Path | None = None
    source: str = "shipped"  # shipped | personal
    unknown_keys: list[str] = field(default_factory=list)

    @property
    def description(self) -> str:
        return str(self.tokens.get("description") or "").strip()

    def section(self, *titles: str) -> str:
        """نص قسم بالعنوان، ومش حساس لحالة الحروف."""
        wanted = {title.strip().lower() for title in titles}
        for title, body in self.sections:
            if title.strip().lower() in wanted:
                return body
        return ""


def _yaml_load(text: str, where: str) -> dict:
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - بيتنفذ بس لو المكتبة ناقصة
        raise DesignError("محتاج PyYAML: pip install PyYAML") from exc
    try:
        data = yaml.safe_load(text) or {}
    except Exception as exc:  # أي ملف متعدل بإيد ممكن يكسر الـYAML
        raise DesignError(f"{where}: YAML مش مظبوط — {exc}") from exc
    if not isinstance(data, dict):
        raise DesignError(f"{where}: لازم يكون مفاتيح وقيم، مش {type(data).__name__}")
    return data


def parse_design_text(
    text: str, path: Path | None = None, source: str = "shipped"
) -> Design:
    """بيقرا DESIGN.md كامل: هيدر + بلوكات yaml + أقسام الماركداون."""
    raw = (text or "").strip()
    if not raw:
        raise DesignError("الملف فاضي")
    tokens: dict = {}
    body = raw
    match = FRONT.match(raw)
    if match:
        tokens.update(_yaml_load(match.group(1), "الهيدر"))
        body = raw[match.end() :]
    for block in YAML_BLOCK.finditer(body):
        data = _yaml_load(block.group(1), "بلوك yaml")
        for key, value in data.items():
            if key in tokens:
                raise DesignError(
                    f"«{key}» متعرّف مرتين — كل مفتاح مرة واحدة بس في الملف"
                )
            tokens[key] = value
    prose = YAML_BLOCK.sub("", body).strip()
    sections: list[tuple[str, str]] = []
    marks = list(SECTION.finditer(prose))
    for index, mark in enumerate(marks):
        start = mark.end()
        end = marks[index + 1].start() if index + 1 < len(marks) else len(prose)
        sections.append((mark.group(1).strip(), prose[start:end].strip()))
    name = str(tokens.get("name") or (path.stem if path else "")).strip()
    if not name:
        raise DesignError("مفيش `name` في التوكنز")
    if not tokens.keys() - {"version", "name", "description", "omitted"}:
        raise DesignError("مفيش توكنز غير الاسم — محتاج ألوان أو خطوط على الأقل")
    unknown = sorted(key for key in tokens if key not in TOP_KEYS)
    return Design(
        name=name,
        tokens=tokens,
        sections=sections,
        path=path,
        source=source,
        unknown_keys=unknown,
    )


def parse_design(path: Path, source: str = "shipped") -> Design:
    file_path = Path(path)
    if not file_path.exists():
        raise DesignError(f"مفيش ملف في {file_path}")
    return parse_design_text(file_path.read_text(encoding="utf-8"), file_path, source)


def design_path(settings: Settings) -> Path | None:
    """ملف صاحبه الأول، وبعده اللي بيتوزع. None = مفيش DESIGN.md خالص."""
    personal = Path(settings.data_dir) / "personal" / "design" / DESIGN_NAME
    if personal.exists():
        return personal
    shipped = Path(settings.repo_root) / "design" / DESIGN_NAME
    if shipped.exists():
        return shipped
    return None


def load_design(settings: Settings) -> Design | None:
    path = design_path(settings)
    if path is None:
        return None
    source = "personal" if "personal" in path.parts else "shipped"
    return parse_design(path, source)


def flatten(node, prefix: str = "") -> dict:
    """بيحوّل الشجرة لمفاتيح بنقط: colors.light.surface."""
    flat: dict = {}
    if not isinstance(node, dict):
        return flat
    for key, value in node.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            flat.update(flatten(value, path))
        else:
            flat[path] = value
    return flat


def resolve_ref(design: Design, value):
    """{colors.primary} → #0A0E13. أي حاجة تانية بترجع زي ما هي."""
    if not isinstance(value, str):
        return value
    match = REF.match(value.strip())
    if not match:
        return value
    return flatten(design.tokens).get(match.group(1).strip())


def _rgb(value) -> tuple[int, int, int] | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not HEX.match(text):
        return None
    digits = text[1:]
    if len(digits) in (3, 4):
        digits = "".join(char * 2 for char in digits[:3])
    if len(digits) == 8:
        digits = digits[:6]
    return int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16)


def _luminance(rgb: tuple[int, int, int]) -> float:
    channels = []
    for part in rgb:
        value = part / 255
        channels.append(
            value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
        )
    red, green, blue = channels
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(first, second) -> float | None:
    """نسبة التباين بين لونين (WCAG). None لو واحدة منهم مش لون سداسي."""
    one, two = _rgb(first), _rgb(second)
    if one is None or two is None:
        return None
    light, dark = sorted((_luminance(one), _luminance(two)), reverse=True)
    return round((light + 0.05) / (dark + 0.05), 2)


def check(design: Design) -> list[Finding]:
    """فحص الملف: أخطاء تمنع الشغل، وتحذيرات ونصائح بتتقال."""
    findings: list[Finding] = []
    colors = design.tokens.get("colors")
    if not isinstance(colors, dict) or not colors:
        findings.append(
            Finding("error", "colors", "مفيش ألوان — الفورمات بيطلب لون primary على الأقل")
        )
    else:
        flat = flatten(colors, "colors")
        for path, value in flat.items():
            if (
                isinstance(value, str)
                and value.strip().startswith("#")
                and not HEX.match(value.strip())
            ):
                findings.append(Finding("error", path, f"قيمة لون مش صحيحة: {value}"))
        if not any(path.split(".")[-1].lower() == "primary" for path in flat):
            findings.append(Finding("error", "colors.primary", "مفيش لون اسمه primary"))
        findings.append(Finding("info", "colors", f"{len(flat)} لون متعرّف"))

    typography = design.tokens.get("typography")
    if not isinstance(typography, dict) or not typography:
        findings.append(
            Finding("warning", "typography", "مفيش خطوط — الشكل هيطلع مختلف كل مرة")
        )
    else:
        for path, value in flatten(typography, "typography").items():
            if path.endswith("fontFamily") and not str(value or "").strip():
                findings.append(Finding("error", path, "اسم الخط فاضي"))

    if not isinstance(design.tokens.get("spacing"), dict):
        findings.append(
            Finding("warning", "spacing", "مفيش هوامش — المسافات هتتخترع كل مرة")
        )

    if not design.section(*OVERVIEW_TITLES):
        findings.append(
            Finding("warning", "sections", "مفيش قسم Overview — مفيش كلام يقول الهوية دي إيه")
        )

    if not design.section(*VOICE_TITLES):
        findings.append(
            Finding(
                "warning",
                "sections",
                "مفيش قسم Voice & Content Strategy — الصوت مش مكتوب، فالكيك هيكتب على مزاجه",
            )
        )

    components = design.tokens.get("components")
    if isinstance(components, dict):
        for name, spec in components.items():
            if not isinstance(spec, dict):
                continue
            background = resolve_ref(design, spec.get("backgroundColor"))
            text = resolve_ref(design, spec.get("textColor"))
            ratio = contrast_ratio(text, background)
            if ratio is None:
                continue
            if ratio < 4.5:
                findings.append(
                    Finding(
                        "warning",
                        f"components.{name}",
                        f"تباين النص على الخلفية {ratio}:1 — أقل من 4.5 ومش هيتقرا",
                    )
                )
            else:
                findings.append(
                    Finding("info", f"components.{name}", f"التباين {ratio}:1")
                )

    for key in design.unknown_keys:
        findings.append(
            Finding("info", key, "مفتاح مش من الفورمات — بيتساب زي ما هو ومش بيتقرا")
        )
    return findings


def index_text(settings: Settings) -> str:
    """سطرين في البرومبت: فيه DESIGN.md وقيمته إيه. مش الملف كله."""
    design = load_design(settings)
    if design is None:
        return ""
    colors = flatten(design.tokens.get("colors") or {}, "colors")
    accent = ""
    for path, value in colors.items():
        if path.split(".")[-1].lower() == "tertiary" and isinstance(value, str):
            accent = f" (اللون المميز {value})"
            break
    return (
        f"شغلي البصري متعرّف في DESIGN.md اسمه «{design.name}»{accent}. "
        "قبل أي حاجة شكلها بصري — برومبت صورة، كارت بوست، PDF، سلايد، صفحة، "
        "تنسيق مستند — نادي أداة `load_design` وخد منها الألوان والخطوط والهوامش "
        "وقواعد الصوت. متخترعش قيم من دماغك، ولو الملف مش فيه القيمة اللي محتاجها "
        "قول إنها ناقصة بدل ما تخمّن."
    )


def style_brief(design: Design) -> str:
    """نسخة قصيرة جدًا للاستخدام جوه برومبت صورة أو تنسيق ملف."""
    lines = [f"الهوية: {design.name}"]
    if design.description:
        lines.append(f"الوصف: {design.description}")
    colors = flatten(design.tokens.get("colors") or {}, "colors")
    if colors:
        pairs = ", ".join(
            f"{path.split('.')[-1]} {value}" for path, value in list(colors.items())[:8]
        )
        lines.append(f"الألوان: {pairs}")
    typography = flatten(design.tokens.get("typography") or {}, "typography")
    fonts = sorted(
        {str(value) for path, value in typography.items() if path.endswith("fontFamily")}
    )
    if fonts:
        lines.append("الخطوط: " + ", ".join(fonts))
    spacing = flatten(design.tokens.get("spacing") or {}, "spacing")
    if spacing:
        lines.append(
            "الهوامش: "
            + ", ".join(
                f"{path.split('.')[-1]} {value}"
                for path, value in list(spacing.items())[:6]
            )
        )
    rounded = flatten(design.tokens.get("rounded") or {}, "rounded")
    if rounded:
        lines.append(
            "الحواف: "
            + ", ".join(
                f"{path.split('.')[-1]} {value}"
                for path, value in list(rounded.items())[:4]
            )
        )
    voice = design.section(*VOICE_TITLES)
    if voice:
        lines.append("الصوت: " + " ".join(voice.split())[:400])
    return "\n".join(lines)


def format_design(design: Design) -> str:
    """الملف كامل كنص: التوكنز + الأقسام. ده اللي أداة `load_design` بترجعه."""
    import yaml

    tokens = yaml.safe_dump(design.tokens, allow_unicode=True, sort_keys=False).strip()
    parts = [f"# {design.name}"]
    if design.description:
        parts.append(design.description)
    parts.append("## التوكنز\n```yaml\n" + tokens + "\n```")
    for title, body in design.sections:
        parts.append(f"## {title}\n{body}")
    text = "\n\n".join(parts)
    return text[:MAX_BODY_CHARS]
