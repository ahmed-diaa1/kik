"""توليد الصور: الملف بيتحفظ في مساحة الشغل، وبيتبعت في الشات بعد الرد."""
from __future__ import annotations

from datetime import datetime

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..image_gen import slug
from ..paths import PathBlocked, display_path, safe_join

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")


def register_media_tools(agent) -> None:
    @agent.tool
    def generate_image(ctx: RunContext[AgentDeps], prompt: str, filename: str = "") -> str:
        """يولّد صورة من وصف ويحفظها في data/workspace/images، وبعدها تتبعت في الشات.

        لو الصورة لكارت أو بوست أو أي حاجة لصاحبك، نادي `load_design` الأول
        وحط الألوان والخطوط والهوامش اللي فيه جوه الوصف.
        """
        images = ctx.deps.images
        if images is None:
            return "مولّد الصور مش متاح في الوضع الحالي."

        root = ctx.deps.settings.images_dir
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        name = (filename or "").strip() or f"{stamp}-{slug(prompt)}.png"
        if not name.lower().endswith(IMAGE_SUFFIXES):
            name += ".png"
        try:
            out_path = safe_join(root, name)
        except PathBlocked as exc:
            return f"مرفوض: {exc}"

        ok, message = images.generate(prompt, out_path)
        if not ok:
            return message

        ctx.deps.db.add_attachment(ctx.deps.chat_id, str(out_path), kind="photo")
        return (
            f"{message}\n"
            f"المكان: {display_path(ctx.deps.settings.workspace_dir, out_path)}\n"
            "(هتوصلك الصورة في الشات)"
        )
