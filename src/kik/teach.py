"""تعليم موضوع من الصفر: خطة مرتبة، خطوة واحدة في المرة.

المبدأ: من الصفر يعني **الترتيب**، مش كمية كلام. الخطة بتتخزن، وكل أسبوع/درس
ليه هدف ومتطلب سابق وتمرين وسؤال تحقق. الكيك مابيعديش لدرس جديد قبل ما
اللي قبله يتحقق (أو صاحب الحساب يقول إنه عدّاه).

المحتوى نفسه بيكتبه الموديل، بس **الهيكل والترتيب والتقدم** في الكود:
- مفيش درس من غير هدف وسؤال تحقق.
- المتطلب السابق لازم يكون خلص.
- التقدم محفوظ في `data/teach.sqlite`.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

MAX_STEPS = 60


@dataclass
class Step:
    index: int
    title: str
    objective: str
    exercise: str = ""
    check: str = ""
    requires: int = 0  # رقم الدرس اللي لازم يخلص قبله (0 = مفيش)
    done: bool = False
    note: str = ""


@dataclass
class Course:
    topic: str
    goal: str = ""
    level: str = "zero"
    steps: list[Step] = field(default_factory=list)
    created: str = ""

    @property
    def next_step(self) -> Step | None:
        for step in self.steps:
            if not step.done:
                return step
        return None

    def progress(self) -> tuple[int, int]:
        done = sum(1 for step in self.steps if step.done)
        return done, len(self.steps)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class TeachStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS courses("
                " topic TEXT PRIMARY KEY, goal TEXT, level TEXT, steps TEXT, created TEXT)"
            )
            conn.commit()

    def save(self, course: Course) -> None:
        payload = json.dumps(
            [
                {
                    "index": step.index,
                    "title": step.title,
                    "objective": step.objective,
                    "exercise": step.exercise,
                    "check": step.check,
                    "requires": step.requires,
                    "done": step.done,
                    "note": step.note,
                }
                for step in course.steps
            ],
            ensure_ascii=False,
        )
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO courses(topic, goal, level, steps, created)"
                " VALUES(?,?,?,?,?)",
                (course.topic, course.goal, course.level, payload, course.created or _now()),
            )
            conn.commit()

    def get(self, topic: str) -> Course | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM courses WHERE topic = ?", ((topic or "").strip(),)
            ).fetchone()
        if row is None:
            return None
        try:
            raw = json.loads(row["steps"] or "[]")
        except json.JSONDecodeError:
            raw = []
        steps = [
            Step(
                index=int(item.get("index", index)),
                title=str(item.get("title", "")),
                objective=str(item.get("objective", "")),
                exercise=str(item.get("exercise", "")),
                check=str(item.get("check", "")),
                requires=int(item.get("requires", 0) or 0),
                done=bool(item.get("done", False)),
                note=str(item.get("note", "")),
            )
            for index, item in enumerate(raw, start=1)
            if isinstance(item, dict)
        ]
        return Course(
            topic=str(row["topic"]),
            goal=str(row["goal"] or ""),
            level=str(row["level"] or "zero"),
            steps=steps,
            created=str(row["created"] or ""),
        )

    def topics(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT topic FROM courses ORDER BY created DESC").fetchall()
        return [str(row["topic"]) for row in rows]


def store(settings: Any) -> TeachStore:
    return TeachStore(Path(getattr(settings, "data_dir", ".")) / "teach.sqlite")


def build_course(topic: str, steps: list[dict[str, Any]], goal: str = "", level: str = "zero") -> Course:
    """بيبني خطة من قايمة دروس (اللي الموديل بيكتبها)، ويتحقق من الشكل."""
    clean_topic = (topic or "").strip()
    if not clean_topic:
        raise ValueError("اكتب موضوع تتعلمه")
    built: list[Step] = []
    for index, item in enumerate(steps[:MAX_STEPS], start=1):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        objective = str(item.get("objective", "")).strip()
        if not title or not objective:
            raise ValueError(f"الدرس {index} ناقصه عنوان أو هدف")
        built.append(
            Step(
                index=index,
                title=title,
                objective=objective,
                exercise=str(item.get("exercise", "") or "").strip(),
                check=str(item.get("check", "") or "").strip(),
                requires=int(item.get("requires", index - 1) or 0),
            )
        )
    if not built:
        raise ValueError("الخطة فاضية — محتاج درس واحد على الأقل")
    return Course(topic=clean_topic, goal=(goal or "").strip(), level=level or "zero", steps=built)


def format_course(course: Course) -> str:
    done, total = course.progress()
    head = f"خطة {course.topic}"
    if course.goal:
        head += f" — الهدف: {course.goal}"
    lines = [head, f"التقدم: {done}/{total}"]
    for step in course.steps:
        mark = "✓" if step.done else "•"
        lines.append(f"{mark} {step.index}. {step.title}: {step.objective}")
        if not step.done and step is course.next_step:
            if step.exercise:
                lines.append(f"    تمرين: {step.exercise}")
            if step.check:
                lines.append(f"    سؤال التحقق: {step.check}")
    upcoming = course.next_step
    if upcoming is None:
        lines.append("خلصت الخطة. راجع بس اللي محتاج مراجعة.")
    return "\n".join(lines)


def complete_step(settings: Any, topic: str, index: int, note: str = "") -> tuple[bool, str]:
    """بيعلّم درس كخلص — بشرط إن متطلبه السابق خلص."""
    shelf = store(settings)
    course = shelf.get(topic)
    if course is None:
        return False, f"مفيش خطة بالاسم ده: {topic}"
    step = next((item for item in course.steps if item.index == index), None)
    if step is None:
        return False, f"مفيش درس رقم {index} في {topic}"
    if step.requires:
        previous = next((item for item in course.steps if item.index == step.requires), None)
        if previous is not None and not previous.done:
            return False, (
                f"لسه مخلصتش الدرس {previous.index} ({previous.title}). "
                "الترتيب مهم: من الصفر يعني واحد ورا التاني."
            )
    step.done = True
    step.note = (note or "").strip()
    shelf.save(course)
    done, total = course.progress()
    following = course.next_step
    tail = f" الجاي: {following.index}. {following.title}" if following else " دي آخر خطوة."
    return True, f"تمام، {index} خلص ({done}/{total}).{tail}"


def format_topics(settings: Any) -> str:
    topics = store(settings).topics()
    if not topics:
        return "مفيش خطط تعليم محفوظة. قول 'علمني كذا من الصفر' وأنا أعمل خطة."
    return "خططك:\n" + "\n".join(f"- {topic}" for topic in topics)
