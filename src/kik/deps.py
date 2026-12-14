"""اللي كل أداة بيوصله وقت الشغل."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .config import Settings
from .db import Database
from .memory import MemoryStore
from .owner_voice import OwnerVoice
from .promises import PromiseLedger
from .scheduler import JobScheduler
from .self_model import SelfModel


@dataclass
class TurnTrace:
    """اللي حصل في الدور ده: أنهي مهارات اتحملت وأنهي فحوص معايير اتسجلت.

    بيتفضّى في أول كل دور، وبيتقرا في الآخر عشان طبقة التحقق تعرف
    إذا كان فيه مهارة اتحملت وما اتحققتش معاييرها.
    """

    skills_loaded: list[str] = field(default_factory=list)
    completions: dict[str, Any] = field(default_factory=dict)

    def reset(self) -> None:
        self.skills_loaded.clear()
        self.completions.clear()

    def skill_loaded(self, name: str) -> None:
        clean = (name or "").strip()
        if clean and clean not in self.skills_loaded:
            self.skills_loaded.append(clean)

    def add(self, check) -> None:
        if check is not None:
            self.completions[check.skill] = check


@dataclass
class AgentDeps:
    settings: Settings
    memory: MemoryStore
    db: Database
    scheduler: JobScheduler | None = None
    chat_id: str = "local"
    # عميل جوجل: GoogleClient في الحقيقة، أو StubGoogle في التجربة والاختبارات
    google: Any = None
    # مولّد الصور: ImageGenerator في الحقيقة، أو StubImages
    images: Any = None
    # ملف كيك عن نفسه + سجل وعوده
    self_model: SelfModel | None = None
    promises: PromiseLedger | None = None
    # صوت صاحب كيك: ملف الوصف + الملاحظات اللي بتتضاف
    owner_voice: OwnerVoice | None = None
    # الكاميرا والرؤية (بيتحقنوا في التجربة والاختبارات)
    camera: Any = None
    vision: Any = None
    # كشّاف GitHub: Scout في الحقيقة، أو StubScout
    scout: Any = None
    # أثر الدور الحالي: مهارات اتحملت + فحوص معايير إنجاز
    trace: TurnTrace = field(default_factory=TurnTrace)
