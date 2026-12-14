"""الطرق اللي كيك بيدخل بيها الاجتماع.

الافتراضي: متصفح حقيقي (Playwright + Chromium) بيدخل كلينك الاجتماع كضيف،
زي أي حد بيفتح اللينك. مفيش SaaS مدفوع في الطريق ده.

ليه مش Vexa/Attendee/MeetingBot؟ كلهم مشاريع مفتوحة بتحل نفس المشكلة، بس
كلهم بيتشغلوا كـ Docker على لينكس (Vexa بيوصي بـ Ubuntu 24.04 وDocker ≥ 26).
على لابتوب ويندوز ده معناه Docker Desktop + WSL2 + صورة متبنية من السورس.
ده شغل تقيل ومش أسهل حاجة تتحط في نسخة أولى، فاخترنا المتصفح المباشر.
الطريق التاني موثّق في README لو صاحب اللابتوب عايزه بعدين.

ملاحظة صريحة: الـ selectors بتاعة صفحات Meet بتتغير. الكود بيحاول، ولو
مالقاش العنصر بيرجع رسالة عربي مفهومة بدل ما يقع.
"""
from __future__ import annotations

from typing import Any

from .config import Settings

JOIN_BUTTONS = ("Ask to join", "Join now", "Join", "اطلب الانضمام", "انضم")
NAME_INPUTS = ("input[aria-label*='name' i]", "input[type='text']", "input[placeholder*='name' i]")
CHAT_BUTTONS = ("button[aria-label*='Chat' i]", "button[aria-label*='دردشة']")
CHAT_INPUTS = ("textarea[aria-label*='message' i]", "textarea[aria-label*='رسالة']", "div[contenteditable='true']")


def playwright_available() -> tuple[bool, str]:
    try:
        import playwright  # noqa: F401
    except Exception:  # noqa: BLE001
        return False, (
            "مش قادر أدخل اجتماع من غير مكتبة المتصفح. شغّل: "
            "pip install -r requirements-meetings.txt && playwright install chromium"
        )
    return True, "تمام"


class StubBackend:
    """باك-إند وهمي للاختبارات والتجربة: مابيفتحش متصفح ولا شبكة."""

    def __init__(self, announce_ok: bool = True, participants: list[str] | None = None):
        self.announce_ok = announce_ok
        self._participants = participants or ["صاحب الحساب", "سارة", "محمد"]
        self.joined = False
        self.announced = False
        self.left = False
        self.url = ""
        self.name = ""
        self.announcement = ""

    def available(self) -> tuple[bool, str]:
        return True, "باك-إند وهمي"

    def join(self, url: str, display_name: str = "Kik") -> tuple[bool, str]:
        self.joined = True
        self.url = url
        self.name = display_name
        return True, "دخلت (وهمي)"

    def announce(self, text: str) -> tuple[bool, str]:
        if not self.announce_ok:
            return False, "الشات مقفول في الاجتماع ده"
        self.announced = True
        self.announcement = text
        return True, "الإعلان اتقال في الشات"

    def participants(self) -> list[str]:
        return list(self._participants)

    def leave(self) -> tuple[bool, str]:
        self.left = True
        return True, "خرجت (وهمي)"


class BrowserMeetBackend:
    """متصفح حقيقي. بيدخل كلينك الاجتماع كضيف باسم Kik."""

    def __init__(self, settings: Settings, headless: bool = False):
        self.settings = settings
        self.headless = headless
        self._page: Any = None
        self._browser: Any = None
        self._playwright: Any = None

    def available(self) -> tuple[bool, str]:
        ok, why = playwright_available()
        if not ok:
            return False, why
        return True, "متصفح جاهز"

    def _open(self):
        from playwright.sync_api import sync_playwright

        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(
            headless=self.headless,
            args=["--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"],
        )
        context = self._browser.new_context(permissions=["microphone"])
        self._page = context.new_page()
        return self._page

    def join(self, url: str, display_name: str = "Kik") -> tuple[bool, str]:
        try:
            page = self._open()
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
        except Exception as exc:  # noqa: BLE001
            return False, f"المتصفح ماقدرش يفتح الاجتماع: {type(exc).__name__}: {str(exc)[:120]}"

        try:
            for selector in NAME_INPUTS:
                box = page.query_selector(selector)
                if box:
                    box.fill(display_name)
                    break
            for label in JOIN_BUTTONS:
                button = page.get_by_role("button", name=label, exact=False)
                if button.count():
                    button.first.click()
                    page.wait_for_timeout(4000)
                    return True, "دخلت الاجتماع (أو استنيت في غرفة الانتظار)"
        except Exception as exc:  # noqa: BLE001
            return False, f"وصلت الصفحة بس ماقدرتش أدوس انضمام: {type(exc).__name__}"
        return False, "وصلت الصفحة بس مالقيتش زر الانضمام (الصفحة اتغيرت؟)"

    def announce(self, text: str) -> tuple[bool, str]:
        page = self._page
        if page is None:
            return False, "مفيش صفحة مفتوحة."
        try:
            for selector in CHAT_BUTTONS:
                button = page.query_selector(selector)
                if button:
                    button.click()
                    page.wait_for_timeout(800)
                    break
            for selector in CHAT_INPUTS:
                box = page.query_selector(selector)
                if box:
                    box.click()
                    box.fill(text)
                    page.keyboard.press("Enter")
                    page.wait_for_timeout(500)
                    return True, "الإعلان اتقال في الشات"
        except Exception as exc:  # noqa: BLE001
            return False, f"ماقدرتش أكتب في الشات: {type(exc).__name__}"
        return False, "مالقيتش خانة الشات في الاجتماع"

    def participants(self) -> list[str]:
        page = self._page
        if page is None:
            return []
        try:
            nodes = page.query_selector_all("[data-participant-id] [data-self-name]")
            return [node.inner_text().strip() for node in nodes if node.inner_text().strip()]
        except Exception:  # noqa: BLE001
            return []

    def leave(self) -> tuple[bool, str]:
        try:
            if self._browser is not None:
                self._browser.close()
            if self._playwright is not None:
                self._playwright.stop()
        except Exception:  # noqa: BLE001
            return False, "خرجت بس المتصفح ماقفلش نضيف."
        finally:
            self._browser = None
            self._playwright = None
            self._page = None
        return True, "خرجت وقفلت المتصفح"
