"""أدوات البوابة: قراءة وديدلاينات وتنزيل، ورفع بعد موافقة بس."""
from __future__ import annotations

from pathlib import Path

from pydantic_ai import RunContext

from ..approvals import request_action
from ..deps import AgentDeps
from ..lms import (
    Item,
    build_portal,
    describe_items,
    is_his_own_file,
    request_upload,
    save_profile,
)
from ..lms import PortalProfile
from ..secrets import SecretStore


def register_lms_tools(agent) -> None:
    @agent.tool
    def lms_add_portal(
        ctx: RunContext[AgentDeps],
        name: str,
        base_url: str,
        deadlines_path: str = "",
        courses_path: str = "",
    ) -> str:
        """يسجل بوابة كورس (اسم + رابط). بيانات الدخول بتتخزن في مخزن الأسرار."""
        profile = PortalProfile(
            name=name.strip(),
            base_url=base_url.strip(),
            deadlines_path=deadlines_path.strip(),
            courses_path=courses_path.strip(),
        )
        path = save_profile(ctx.deps.settings, profile)
        return (
            f"البوابة اتسجلت: {profile.name} → {profile.base_url}\n"
            f"الملف: {path}\n"
            "بيانات الدخول بتتخزن بمخزن الأسرار المحلي، مش في الريبو ومش في الشات."
        )

    @agent.tool
    def lms_login(ctx: RunContext[AgentDeps], portal: str, username: str) -> str:
        """يسجل الدخول للبوابة. الباسورد بيتقرا من المخزن، مش من الشات.

        لو البوابة بتستخدم SSO أو تحقق بخطوتين، الدالة بترجع إن ده محتاج تدخّل منه.
        """
        from ..lms import build_portal as build

        client, error = build(ctx.deps.settings, portal)
        if client is None:
            return error
        store = SecretStore(ctx.deps.settings)
        password = store.get(f"{portal}:{username}")
        if not password:
            return (
                f"مفيش باسورد محفوظ لـ {username} على بوابة {portal}. "
                "حطه في مخزن الأسرار الأول (مش في الشات)."
            )
        ok, message = client.login(username, password)
        return message if ok else f"{message} — لو البوابة SSO/MFA، محتاج تدخل انت."

    @agent.tool
    def lms_deadlines(ctx: RunContext[AgentDeps], portal: str) -> str:
        """يقرا الديدلاينات والمواد من البوابة."""
        client, error = build_portal(ctx.deps.settings, portal)
        if client is None:
            return error
        items, error = client.fetch()
        if error:
            return error
        return describe_items(items)

    @agent.tool
    def lms_download(ctx: RunContext[AgentDeps], portal: str, item_id: str, folder: str = "lms") -> str:
        """ينزّل مادة أو ملف واجب من البوابة على الديسك."""
        client, error = build_portal(ctx.deps.settings, portal)
        if client is None:
            return error
        items, error = client.fetch()
        if error:
            return error
        item = next((row for row in items if row.id == item_id), None)
        if item is None:
            return f"مفيش حاجة بالرقم {item_id}."
        target = Path(ctx.deps.settings.workspace_dir) / folder / (item.title[:40] or item.id)
        ok, message = client.download(item, target)
        return message

    @agent.tool
    def lms_upload(ctx: RunContext[AgentDeps], portal: str, item_id: str, file_path: str) -> str:
        """يرفع ملف على واجب — بعد موافقة /confirm، والملف لازم يكون من إعداده.

        كيك مابيكتبش واجبات ومابيسلّمهاش بدل صاحبه.
        """
        client, error = build_portal(ctx.deps.settings, portal)
        if client is None:
            return error
        items, error = client.fetch()
        if error:
            return error
        item = next((row for row in items if row.id == item_id), None)
        if item is None:
            return f"مفيش واجب بالرقم {item_id}."
        ok, pending_id = request_upload(
            ctx.deps.db, ctx.deps.settings, ctx.deps.chat_id, portal, item.title, file_path
        )
        if not ok:
            return pending_id
        return (
            f"سجلت طلب رفع {pending_id} لـ \"{item.title}\".\n"
            f"لو موافق اكتب: /confirm {pending_id}\n"
            "الملف لازم يكون في data/workspace/uploads/ (ملف انت حطيته، مش ملف كيك عمله)."
        )
