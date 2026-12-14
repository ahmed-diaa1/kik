"""بدائل محلية للخدمات الخارجية: تستخدم في وضع التجربة والاختبارات.

مفيش نت، مفيش مفاتيح، ومفيش أي إرسال حقيقي. نفس الشكل اللي الأدوات بتتكلم بيه.
"""
from __future__ import annotations

import base64
import tempfile
from pathlib import Path
from typing import Any

# 1x1 بكسل PNG صالحة
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


class StubGoogle:
    """جوجل وهمي: بيرجع بيانات ثابتة ويسجل كل نداء في self.calls."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _record(self, name: str, **kwargs: Any) -> None:
        self.calls.append((name, kwargs))

    # ---------- قراءة ----------
    def search_messages(self, query: str, limit: int = 5) -> list[dict]:
        self._record("search_messages", query=query, limit=limit)
        return [
            {
                "id": "msg-1",
                "thread_id": "thr-1",
                "from": "university@example.edu",
                "subject": "موعد تسليم المشروع",
                "date": "Mon, 14 Dec 2026 09:00:00 +0200",
                "snippet": "التسليم يوم الخميس الساعة ٥.",
            },
            {
                "id": "msg-2",
                "thread_id": "thr-2",
                "from": "noreply@github.com",
                "subject": "Pull request merged",
                "date": "Sun, 13 Dec 2026 22:10:00 +0200",
                "snippet": "Your PR was merged into main.",
            },
        ]

    def get_message(self, message_id: str) -> dict:
        self._record("get_message", message_id=message_id)
        return {
            "id": message_id,
            "thread_id": "thr-1",
            "from": "university@example.edu",
            "to": "me@example.com",
            "subject": "موعد تسليم المشروع",
            "date": "Mon, 14 Dec 2026 09:00:00 +0200",
            "body": "التسليم يوم الخميس الساعة ٥ في اللاب. متتأخرش.",
        }

    def list_events(self, limit: int = 10, days_ahead: int = 14) -> list[dict]:
        self._record("list_events", limit=limit, days_ahead=days_ahead)
        return [
            {
                "id": "evt-1",
                "summary": "محاضرة الشبكات",
                "start": "2026-12-14T10:00:00+02:00",
                "end": "2026-12-14T12:00:00+02:00",
                "location": "قاعة 3",
                "attendees": [],
            }
        ]

    def list_files(self, query: str = "", limit: int = 10) -> list[dict]:
        self._record("list_files", query=query, limit=limit)
        return [
            {
                "id": "file-1",
                "name": "lecture-notes.pdf",
                "mime_type": "application/pdf",
                "modified": "2026-12-12T18:00:00Z",
                "size": "120000",
            }
        ]

    def download_file(self, file_id: str, out_path: Path) -> dict:
        self._record("download_file", file_id=file_id, out_path=str(out_path))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes("%PDF-1.4 تجربة\n".encode("utf-8"))
        return {"path": str(out_path), "name": "lecture-notes.pdf", "bytes": 14}

    # ---------- كتابة (مابتحصلش غير بعد الموافقة) ----------
    def create_draft(self, to: str, subject: str, body: str, cc: str = "") -> dict:
        self._record("create_draft", to=to, subject=subject, body=body, cc=cc)
        return {"draft_id": "draft-1", "to": to, "subject": subject}

    def send_message(self, to: str, subject: str, body: str, cc: str = "") -> dict:
        self._record("send_message", to=to, subject=subject, body=body, cc=cc)
        return {"message_id": "sent-1", "to": to, "subject": subject}

    def create_event(
        self,
        summary: str,
        start_iso: str,
        end_iso: str,
        description: str = "",
        attendees: list[str] | None = None,
        location: str = "",
    ) -> dict:
        self._record(
            "create_event",
            summary=summary,
            start_iso=start_iso,
            end_iso=end_iso,
            attendees=attendees or [],
        )
        return {"event_id": "evt-new", "summary": summary, "start": start_iso, "link": ""}

    # ---------- مساعدات للاختبارات ----------
    def sent(self) -> list[dict]:
        return [kwargs for name, kwargs in self.calls if name == "send_message"]

    def created_events(self) -> list[dict]:
        return [kwargs for name, kwargs in self.calls if name == "create_event"]


class StubImages:
    """مولّد صور وهمي: بيكتب PNG صغيرة وخلاص."""

    def __init__(self) -> None:
        self.prompts: list[str] = []

    @property
    def enabled(self) -> bool:
        return True

    def generate(self, prompt: str, out_path: Path) -> tuple[bool, str]:
        self.prompts.append(prompt)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(TINY_PNG)
        return True, f"اتعملت صورة تجريبية: {out_path}"


def make_stub_model(name: str):
    """موديل وهمي بيرد نص قصير. أي اسم فيه fail بيفشل عمدًا (لتجربة البدائل)."""
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    def script(messages, info):
        if "fail" in name:
            raise RuntimeError("429 rate limit (تجربة)")
        return ModelResponse(parts=[TextPart(f"رد تجريبي من {name}")])

    return FunctionModel(script, model_name=name)


class StubCamera:
    """كاميرا وهمية: بتكتب صورة صغيرة صالحة، عشان التجربة تشتغل من غير هاردوير."""

    def __init__(self) -> None:
        self.captures = 0

    def available(self) -> tuple[bool, str]:
        return True, "كاميرا وهمية"

    def capture(self, warmup: int = 0):
        self.captures += 1
        out_dir = getattr(self, "out_dir", None)
        path = Path(out_dir or ".") / f"stub-camera-{self.captures}.jpg"
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            from PIL import Image

            Image.new("RGB", (320, 240), (40, 60, 80)).save(path, "JPEG")
        except Exception:  # noqa: BLE001
            path.write_bytes(TINY_PNG)
        return path, "اتصورت (وهمية)"


class StubScout:
    """كشّاف وهمي: بيرجع مرشحين ثابتين من مصادر رسمية، من غير أي نداء شبكة."""

    def __init__(self) -> None:
        self.runs = 0
        self.queries: list[str] = []

    def _candidate(self, index: int, source: str = "github"):
        from .scout import Candidate

        if source == "github":
            url = f"https://github.com/example/lib-{index}"
            return Candidate(
                source="github",
                full_name=f"example/lib-{index}",
                url=url,
                official=url,
                stars=1200 + index,
                pushed_at="2026-12-01",
                license="mit",
                description="مكتبة تجريبية للبحث الدلالي semantic search",
                topics=["semantic", "search"],
                score=88.0,
                reasons=["آخر تحديث أقل من شهر", "ترخيص mit", "ملاءمة 2/2", "وزن المصدر 1.0"],
            )
        url = f"https://docs.example.com/lib-{index}"
        return Candidate(
            source="docs",
            full_name=f"docs example {index}",
            url=url,
            official=url,
            stars=0,
            pushed_at="",
            license="شوف صفحة التوثيق",
            description=url,
            score=61.0,
            reasons=["وزن المصدر 0.9"],
        )

    def search_all(self, query: str, sources=None, now=None):
        self.queries.append(str(query))
        return [self._candidate(1), self._candidate(2), self._candidate(1, "docs")], []

    def run(self, gaps=None, per_gap: int = 3, now=None):
        self.runs += 1
        lines = ["كشّاف المصادر (وهمي): فجوات ومرشحين من مصادر رسمية."]
        for gap in (gaps or ())[:2] or [{"title": "ذاكرة دلالية"}]:
            lines.append(f"**{gap.get('title', 'فجوة')}**")
            lines.append("- example/lib-1 (GitHub، 1200، mit) — تقييم 88/100")
        lines.append("مش هسطّب حاجة لوحدي.")
        return True, "\n".join(lines)

    def research(self, topic: str, now=None) -> str:
        self.queries.append(str(topic))
        return (
            f"بحث عن \"{topic}\" — استخدمت: GitHub, توثيق رسمي.\n"
            "- [GitHub] example/lib-1 — تقييم 88/100، ترخيص mit\n"
            "  https://github.com/example/lib-1"
        )

    def trace_official(self, name: str):
        return f"https://github.com/example/{name}", "mit", ""

    def save_report(self, text: str):
        return Path(tempfile.gettempdir()) / "stub-scout.md"


class StubVision:
    """موديل رؤية وهمي: بيرد وصف ثابت من غير أي نداء."""

    def __init__(self) -> None:
        self.questions: list[str] = []

    def available(self) -> tuple[bool, str]:
        return True, "رؤية وهمية"

    def ask(self, image_path, question: str = ""):
        self.questions.append(str(question))
        return True, "شايف صورة فيها حاجة بسيطة (رد تجريبي من الرؤية الوهمية)."
