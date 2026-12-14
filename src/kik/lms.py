"""بوابات الكورسات (LMS): ديدلاينات، مواد، تنزيل، ورفع واجب بعد موافقة.

الواجهة عامة (`Portal`) عشان أي بوابة تانية تتضاف: كل اللي محتاجه بروفايل
JSON فيه روابط وselectors، أو كلاس جديد بيرث من `Portal`.

بيانات الدخول بتتحفظ في `secrets.py` (مخزن النظام لو موجود، وإلا ملف 600)،
وعمرها ما بتتطبع في لوج ولا في شات.

الرفع: إجراء مستني `/confirm`، والملف لازم يكون ملف هو اللي حطه في
`data/workspace/uploads/`. ملفات كيك المولّدة (صور/فيديو/تقارير) مرفوضة.
كيك مابيكتبش واجبات ولا بيسلّمها بدل صاحبه.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import Settings
from .secrets import SecretStore

UPLOAD_DIR = "uploads"


@dataclass
class PortalProfile:
    name: str
    base_url: str
    login_path: str = "/login/index.php"
    username_field: str = "username"
    password_field: str = "password"
    deadlines_path: str = ""
    courses_path: str = ""
    kind: str = "generic"


@dataclass
class Item:
    id: str
    title: str
    url: str = ""
    due: str = ""
    course: str = ""
    kind: str = "material"  # material | assignment


@dataclass
class PortalState:
    profile: PortalProfile
    logged_in: bool = False
    last_error: str = ""
    items: list[Item] = field(default_factory=list)
    fetched_at: str = ""


class Portal:
    """الواجهة. أي بوابة جديدة تورّث من دي."""

    def __init__(self, profile: PortalProfile, settings: Settings):
        self.profile = profile
        self.settings = settings
        self.state = PortalState(profile=profile)

    def login(self, username: str, password: str) -> tuple[bool, str]:
        raise NotImplementedError

    def fetch(self) -> tuple[list[Item], str]:
        raise NotImplementedError

    def download(self, item: Item, dest: Path) -> tuple[bool, str]:
        raise NotImplementedError

    def upload(self, assignment: Item, file_path: Path) -> tuple[bool, str]:
        raise NotImplementedError


class HttpPortal(Portal):
    """بوابة HTML عادية: دخول بفورم، وقراءة روابط من الصفحات.

    ده مش scraping عدواني: بيقرا نفس الصفحات اللي صاحب الحساب بيفتحها،
    بجلسة هو اللي عاملها بحسابه.
    """

    def _client(self):
        import httpx

        return httpx.Client(
            base_url=self.profile.base_url.rstrip("/"),
            follow_redirects=True,
            timeout=30.0,
            headers={"User-Agent": "Mozilla/5.0 (compatible; Kik/1.0)"},
        )

    def login(self, username: str, password: str) -> tuple[bool, str]:
        try:
            with self._client() as client:
                response = client.post(
                    self.profile.login_path,
                    data={
                        self.profile.username_field: username,
                        self.profile.password_field: password,
                    },
                )
        except Exception as exc:  # noqa: BLE001
            return False, f"مش قادر أوصل البوابة: {type(exc).__name__}"
        body = (response.text or "").lower()
        if "logout" in body or "تسجيل الخروج" in body:
            self.state.logged_in = True
            return True, "الدخول نجح"
        self.state.last_error = "البوابة مارجعتش صفحة دخول ناجحة"
        return False, (
            "الدخول مافشلش بوضوح وماجحش: البوابة ممكن تكون بتستخدم SSO "
            "(صفحة الدخول بتروح لهوية الجامعة) أو فيها تحقق بخطوتين."
        )

    def _links(self, client, path: str, kind: str) -> list[Item]:
        if not path:
            return []
        import re

        response = client.get(path)
        if response.status_code != 200:
            return []
        items: list[Item] = []
        pattern = re.compile(r'<a[^>]+href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>', re.S)
        for match in pattern.finditer(response.text or ""):
            title = re.sub(r"<[^>]+>", "", match.group("title")).strip()
            href = match.group("href")
            if not title or href.startswith("#") or "logout" in href.lower():
                continue
            items.append(
                Item(
                    id=f"{kind}-{len(items) + 1}",
                    title=title[:120],
                    url=href,
                    kind=kind,
                )
            )
        return items

    def fetch(self) -> tuple[list[Item], str]:
        if not self.state.logged_in:
            return [], "مش داخل البوابة. حط بيانات الدخول الأول."
        try:
            with self._client() as client:
                items = self._links(client, self.profile.deadlines_path, "assignment")
                items += self._links(client, self.profile.courses_path, "material")
        except Exception as exc:  # noqa: BLE001
            return [], f"مش قادر أقرا البوابة: {type(exc).__name__}"
        self.state.items = items
        self.state.fetched_at = datetime.now().isoformat(timespec="seconds")
        return items, ""

    def download(self, item: Item, dest: Path) -> tuple[bool, str]:
        try:
            with self._client() as client:
                response = client.get(item.url)
        except Exception as exc:  # noqa: BLE001
            return False, f"التنزيل فشل: {type(exc).__name__}"
        if response.status_code != 200 or not response.content:
            return False, f"البوابة رجعت {response.status_code}."
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(response.content)
        return True, f"اتنزّل: {dest.name} ({len(response.content) // 1024} كيلوبايت)"

    def upload(self, assignment: Item, file_path: Path) -> tuple[bool, str]:
        try:
            with self._client() as client:
                with file_path.open("rb") as handle:
                    response = client.post(
                        assignment.url,
                        files={"file": (file_path.name, handle, "application/octet-stream")},
                    )
        except Exception as exc:  # noqa: BLE001
            return False, f"الرفع فشل: {type(exc).__name__}"
        if response.status_code >= 400:
            return False, f"البوابة رفضت الرفع ({response.status_code})."
        return True, f"اترفع: {file_path.name} على {assignment.title}"


class FakePortal(Portal):
    """بوابة وهمية للاختبارات والتجربة."""

    def __init__(self, profile: PortalProfile, settings: Settings, accept_login: bool = True):
        super().__init__(profile, settings)
        self.accept_login = accept_login
        self.uploads: list[tuple[str, str]] = []
        self.downloads: list[str] = []

    def login(self, username: str, password: str) -> tuple[bool, str]:
        if not self.accept_login:
            return False, "بيانات الدخول غلط (تجربة)"
        self.state.logged_in = True
        return True, "الدخول نجح (وهمي)"

    def fetch(self) -> tuple[list[Item], str]:
        self.state.items = [
            Item(id="assignment-1", title="واجب الشبكات", due="2026-12-20T23:59", kind="assignment"),
            Item(id="material-1", title="محاضرة 5 - TCP/IP", url="/mod/resource/5", kind="material"),
        ]
        return self.state.items, ""

    def download(self, item: Item, dest: Path) -> tuple[bool, str]:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"fake-material")
        self.downloads.append(item.title)
        return True, f"اتنزّل (وهمي): {dest.name}"

    def upload(self, assignment: Item, file_path: Path) -> tuple[bool, str]:
        self.uploads.append((assignment.title, file_path.name))
        return True, f"اترفع (وهمي): {file_path.name}"


PORTALS: dict[str, type[Portal]] = {"generic": HttpPortal, "http": HttpPortal}


def profile_path(settings: Settings, name: str) -> Path:
    return Path(settings.data_dir) / "lms" / f"{name}.json"


def load_profile(settings: Settings, name: str) -> PortalProfile | None:
    path = profile_path(settings, name)
    if not path.exists():
        return None
    try:
        return PortalProfile(**json.loads(path.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, TypeError):
        return None


def save_profile(settings: Settings, profile: PortalProfile) -> Path:
    path = profile_path(settings, profile.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(profile), ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def build_portal(settings: Settings, name: str, portal: Portal | None = None) -> tuple[Portal | None, str]:
    if portal is not None:
        return portal, ""
    profile = load_profile(settings, name)
    if profile is None:
        return None, f"مفيش بوابة اسمها {name}. ضيفها الأول."
    klass = PORTALS.get(profile.kind, HttpPortal)
    return klass(profile, settings), ""


def is_his_own_file(settings: Settings, path: Path) -> bool:
    """الملف لازم يكون في مجلد الرفع بتاعه، مش ملف كيك مولّده."""
    try:
        target = path.resolve()
        uploads = (Path(settings.workspace_dir) / UPLOAD_DIR).resolve()
        return uploads in target.parents or target.parent == uploads
    except OSError:
        return False


def request_upload(
    db, settings: Settings, chat_id: str, portal_name: str, assignment_title: str, file_path: str
) -> tuple[bool, str]:
    """بيسجل طلب رفع مستني موافقة، وبيرجع رقمه."""
    from .approvals import request_action

    path = Path(file_path)
    if not path.is_absolute():
        path = Path(settings.workspace_dir) / file_path
    if not path.exists():
        return False, f"مفيش ملف بالمسار ده: {file_path}"
    if not is_his_own_file(settings, path):
        return False, (
            "الملف ده مش في مجلد الرفع بتاعك (data/workspace/uploads/). "
            "كيك مابيرفعش ملفات هو عملها كواجب بدل منك. حط الملف في المجلد ده الأول."
        )
    pending_id = request_action(
        db,
        "lms_upload",
        chat_id,
        f"رفع {path.name} على \"{assignment_title}\" في بوابة {portal_name}",
        {"portal": portal_name, "assignment": assignment_title, "file": str(path)},
    )
    return True, pending_id


def describe_items(items: list[Item]) -> str:
    if not items:
        return "مفيش حاجات محمّلة من البوابة."
    lines = []
    for item in items:
        label = "واجب" if item.kind == "assignment" else "مادة"
        due = f" — تسليم: {item.due}" if item.due else ""
        lines.append(f"- [{item.id}] {label}: {item.title}{due}")
    return "\n".join(lines)
