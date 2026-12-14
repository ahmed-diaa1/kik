"""وضع الترجمة الفورية: كلامه عربي → إنجليزي للطرف التاني، وكلامهم → عربي له.

قواعد:
- **اللغة بتتكشف لكل جملة لوحدها**، مش مرة واحدة للمكالمة. اللي قدامه لو
  بدّل بين إنجليزي وفرنسي وعربي في نفس المحادثة، كل جملة بتترجم للي بعدها.
- **المصطلحات التقنية بتفضل لاتيني** زي ما اتقالت: بنحمي كل توكن لاتيني
  (DNS، TCP/IP، Kubernetes) وكمان قايمة مصطلحات هو بيثبّتها، قبل الترجمة
  وبنرجّعها بعدها.
- **الترانسكريبت على الشاشة**: كل جملة بتتسجل بالوقت والاتجاه واللغة.
- **الترجمة بموديل** (مش مكتبة ترجمة محلية)، فالجودة والسرعة بتاعة الموديل.
  التقسيم لمقاطع (chunks) بيقلل الإحساس بالانتظار، مش بيشيله.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import Settings

TERMS_FILE = "terms.txt"
MAX_CHUNK_CHARS = 240
LATIN_TOKEN = r"[A-Za-z][A-Za-z0-9._+#/-]{1,}"
FRENCH_HINTS = ("é", "è", "ê", "à", "ç", "ù", "œ", "’est", " les ", " des ", " pour ")


@dataclass
class Utterance:
    at: str
    speaker: str  # owner | other
    detected: str  # ar | en | fr | other
    source_text: str
    translated: str
    target: str
    ok: bool = True
    note: str = ""

    def line(self) -> str:
        arrow = f"{self.detected}→{self.target}"
        return f"[{self.at}] {self.speaker} ({arrow}): {self.translated}"


def terms_path(settings: Settings) -> Path:
    return Path(settings.data_dir) / "interpreter" / TERMS_FILE


def load_terms(settings: Settings) -> list[str]:
    path = terms_path(settings)
    if not path.exists():
        return []
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]


def add_term(settings: Settings, term: str) -> tuple[bool, str]:
    clean = (term or "").strip()
    if not clean:
        return False, "اكتب المصطلح."
    path = terms_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = load_terms(settings)
    if clean in existing:
        return True, f"المصطلح \"{clean}\" متثبت خلاص."
    with path.open("a", encoding="utf-8") as handle:
        handle.write(clean + "\n")
    return True, f"اتثبت: {clean}"


def detect_utterance(text: str) -> str:
    """لغة الجملة: عربي، إنجليزي، فرنسي، أو مش معروف."""
    body = (text or "").strip()
    if not body:
        return "unknown"
    arabic = sum(1 for char in body if "\u0600" <= char <= "\u06ff")
    latin = sum(1 for char in body if char.isascii() and char.isalpha())
    if arabic and arabic >= latin:
        return "ar"
    lowered = body.lower()
    if any(hint in lowered for hint in FRENCH_HINTS):
        return "fr"
    return "en" if latin else "unknown"


def _protect(text: str, terms: list[str]) -> tuple[str, dict[str, str]]:
    """بيحوّل المصطلحات لرموز مؤقتة قبل الترجمة."""
    mapping: dict[str, str] = {}
    protected = text or ""
    for index, term in enumerate(sorted(terms, key=len, reverse=True), start=1):
        if term and term in protected:
            token = f"⟦T{index}⟧"
            mapping[token] = term
            protected = protected.replace(term, token)
    import re

    for match in sorted(set(re.findall(LATIN_TOKEN, text or "")), key=len, reverse=True):
        token = f"⟦L{len(mapping) + 1}⟧"
        if token in protected:
            continue
        mapping[token] = match
        protected = protected.replace(match, token)
    return protected, mapping


def _restore(text: str, mapping: dict[str, str]) -> str:
    restored = text or ""
    for token, term in mapping.items():
        restored = restored.replace(token, term)
    return restored


def chunk(text: str, size: int = MAX_CHUNK_CHARS) -> list[str]:
    """تقسيم لمقاطع عند علامات الوقف، عشان الترجمة تبدأ قبل ما الجملة تخلص."""
    body = (text or "").strip()
    if len(body) <= size:
        return [body] if body else []
    parts: list[str] = []
    current = ""
    for piece in body.replace("؟", "? ").replace("!", "! ").split(" "):
        candidate = f"{current} {piece}".strip()
        if len(candidate) > size and current:
            parts.append(current)
            current = piece
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


def target_for(speaker: str, other_language: str = "en") -> str:
    return "en" if speaker == "owner" else "ar"


INSTRUCTIONS = (
    "انت مترجم فوري. ترجم النص من غير زيادة ولا شرح ولا تعليق. "
    "سيب الرموز اللي شكلها ⟦T1⟧ أو ⟦L1⟧ زي ما هي بالظبط. "
    "حافظ على نبرة الكلام العادية، وماتلطفش الكلام ولا تشيل أي معنى."
)


class Interpreter:
    """بيدير المحادثة: كل جملة بتتكشف وتترجم وتتسجل."""

    def __init__(self, settings: Settings, translator=None, model=None):
        self.settings = settings
        self._translator = translator
        self._model = model
        self.entries: list[Utterance] = []

    # ---------- الترجمة ----------
    def _agent(self):
        if self._model is None:
            from .providers import build_model

            self._model = build_model(self.settings.model, self.settings.ollama_base_url)
        from pydantic_ai import Agent

        return Agent(self._model, instructions=INSTRUCTIONS, name="kik-interpreter")

    def translate(self, text: str, target: str) -> tuple[bool, str]:
        if self._translator is not None:
            return self._translator(text, target)
        try:
            agent = self._agent()
            result = agent.run_sync(f"ترجم لـ {target}:\n{text}")
            return True, str(result.output).strip()
        except Exception as exc:  # noqa: BLE001
            return False, f"الترجمة فشلت: {type(exc).__name__}"

    # ---------- الجملة ----------
    def handle(self, text: str, speaker: str = "owner", at: str = "") -> Utterance:
        moment = at or datetime.now().strftime("%H:%M:%S")
        detected = detect_utterance(text)
        target = target_for(speaker)
        if detected == "unknown":
            entry = Utterance(moment, speaker, detected, text, text, target, False, "مفيش كلام مفهوم")
            self.entries.append(entry)
            return entry
        if detected == target:
            entry = Utterance(moment, speaker, detected, text, text, target, True, "نفس اللغة")
            self.entries.append(entry)
            return entry

        terms = load_terms(self.settings)
        masked, mapping = _protect(text, terms)
        pieces = chunk(masked)
        outputs: list[str] = []
        for piece in pieces:
            ok, translated = self.translate(piece, target)
            if not ok:
                entry = Utterance(moment, speaker, detected, text, "", target, False, translated)
                self.entries.append(entry)
                return entry
            outputs.append(translated)
        final = _restore(" ".join(outputs), mapping)
        entry = Utterance(moment, speaker, detected, text, final, target)
        self.entries.append(entry)
        return entry

    # ---------- الترانسكريبت ----------
    def transcript(self, limit: int = 40) -> str:
        if not self.entries:
            return "مفيش كلام في المحادثة دي لسه."
        return "\n".join(entry.line() for entry in self.entries[-limit:])

    def save(self, folder: Path | None = None) -> Path:
        target = Path(folder or (Path(self.settings.data_dir) / "interpreter"))
        target.mkdir(parents=True, exist_ok=True)
        path = target / f"session-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
        import json

        path.write_text(
            json.dumps([asdict(entry) for entry in self.entries], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path
