"""فهم الصور: بنبعت الصورة نفسها للموديل ونسأله عليها.

الموديل لازم يكون بيشوف (Gemini، GPT-4o، Claude، أو llava على Ollama).
لو الموديل مش بيشوف، الموديل بيرد بخطأ، وإحنا بنحوّله لرسالة عربي مفهومة.
"""
from __future__ import annotations

from pathlib import Path

from .config import Settings
from .providers import build_model, is_stub, missing_key, provider_available

MEDIA_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

MAX_IMAGE_BYTES = 12 * 1024 * 1024

DEFAULT_QUESTION = "ايه اللي في الصورة دي؟ قولي باختصار."

INSTRUCTIONS = (
    "انت كيك. بتبص على صورة وبتجاوب على سؤال صاحبك بالمصري في جمل قصيرة. "
    "قول اللي شايفه بالظبط، ولو الصورة مش واضحة أو مش مبين فيها حاجة قول كده "
    "بدل ما تخمّن."
)


class VisionError(RuntimeError):
    pass


class VisionEngine:
    """غلاف بسيط حوالين موديل بيشوف."""

    def __init__(self, settings: Settings, model=None):
        self.settings = settings
        self._model = model

    @property
    def model_name(self) -> str:
        return (self.settings.vision_model or self.settings.model).strip()

    def available(self) -> tuple[bool, str]:
        name = self.model_name
        if is_stub(name):
            return True, "موديل وهمي"
        if provider_available(name):
            return True, name
        return False, (
            missing_key(name)
            or f"الموديل '{name}' مش جاهز. حط مفتاحه في .env أو غيّر VISION_MODEL."
        )

    def _build(self):
        if self._model is not None:
            return self._model
        return build_model(self.model_name, self.settings.ollama_base_url)

    def ask(self, image_path: Path, question: str = "") -> tuple[bool, str]:
        path = Path(image_path)
        if not path.exists():
            return False, f"مفيش صورة بالمسار ده: {path}"
        media_type = MEDIA_TYPES.get(path.suffix.lower(), "image/jpeg")
        size = path.stat().st_size
        if size == 0:
            return False, "الصورة فاضية (صفر بايت)."
        if size > MAX_IMAGE_BYTES:
            return False, f"الصورة كبيرة أوي ({size // (1024 * 1024)} ميجا)."

        ok, why = self.available()
        if not ok:
            return False, why

        try:
            from pydantic_ai import Agent, BinaryContent

            agent = Agent(self._build(), instructions=INSTRUCTIONS, name="kik-vision")
            result = agent.run_sync(
                [
                    question.strip() or DEFAULT_QUESTION,
                    BinaryContent(data=path.read_bytes(), media_type=media_type),
                ]
            )
            return True, str(result.output).strip()
        except Exception as exc:  # noqa: BLE001
            return False, (
                "مش قادر أبص على الصورة بالموديل ده. "
                f"({type(exc).__name__}: {str(exc)[:160]}). "
                "لو الموديل مش بيشوف، حط VISION_MODEL بموديل بيشوف زي google:gemini-flash-latest."
            )
