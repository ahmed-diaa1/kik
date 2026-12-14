"""أدوات محلية للحواس: كاميرا، نظر في صورة، تعديل صور، فيديو.

كل أداة بترجع رسالة عربي مفهومة لو الجهاز أو المكتبة أو المفتاح مش موجود.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from pydantic_ai import RunContext

from ..deps import AgentDeps
from ..image_edit import edit_ai, edit_local
from ..image_source import fetch_image
from ..video_summary import summarize
from ..paths import PathBlocked, display_path, safe_join
from ..video import make_video as render_video
from ..video import video_from_prompt


def _out_name(prefix: str, suffix: str, name: str = "") -> str:
    if (name or "").strip():
        clean = name.strip()
        return clean if clean.lower().endswith(suffix) else clean + suffix
    return f"{prefix}-{datetime.now().strftime('%Y%m%d-%H%M%S')}{suffix}"


def register_local_media_tools(agent) -> None:
    @agent.tool
    def take_photo(ctx: RunContext[AgentDeps]) -> str:
        """ياخد صورة من كاميرا اللابتوب ويحفظها في مساحة الشغل."""
        camera = ctx.deps.camera
        if camera is None:
            return "الكاميرا مش متاحة في الوضع الحالي."
        try:
            path, message = camera.capture()
        except Exception as exc:  # noqa: BLE001
            return f"الكاميرا وقعت: {type(exc).__name__}: {exc}"
        if path is None:
            return message
        ctx.deps.db.add_attachment(ctx.deps.chat_id, str(path), kind="photo")
        return (
            f"{message}\n"
            f"المكان: {display_path(ctx.deps.settings.workspace_dir, Path(path))}"
        )

    @agent.tool
    def look_through_camera(ctx: RunContext[AgentDeps], question: str = "") -> str:
        """يصور من الكاميرا ويرد على سؤالك عن اللي قدامها."""
        camera = ctx.deps.camera
        vision = ctx.deps.vision
        if camera is None or vision is None:
            return "الكاميرا أو الرؤية مش متاحة في الوضع الحالي."
        try:
            path, message = camera.capture()
        except Exception as exc:  # noqa: BLE001
            return f"الكاميرا وقعت: {type(exc).__name__}: {exc}"
        if path is None:
            return message

        ok, answer = vision.ask(Path(path), question or "ايه اللي في الصورة دي؟")
        ctx.deps.db.add_attachment(ctx.deps.chat_id, str(path), kind="photo")
        if not ok:
            return f"اتصورت بس مش قادر أبص عليها: {answer}"
        return f"{answer}\n\n(الصورة اتحفظت في مساحة الشغل وهتوصلك في الشات)"

    @agent.tool
    def ask_about_image(ctx: RunContext[AgentDeps], path: str, question: str = "") -> str:
        """يسأل عن صورة موجودة في مساحة الشغل (مش لازم من الكاميرا)."""
        vision = ctx.deps.vision
        if vision is None:
            return "الرؤية مش متاحة في الوضع الحالي."
        try:
            target = safe_join(ctx.deps.settings.workspace_dir, path)
        except PathBlocked as exc:
            return f"مرفوض: {exc}"
        ok, answer = vision.ask(target, question or "")
        return answer if ok else f"مش قادر أبص على الصورة: {answer}"

    @agent.tool
    def edit_image(
        ctx: RunContext[AgentDeps],
        path: str,
        op: str,
        out_name: str = "",
        width: int = 0,
        height: int = 0,
        degrees: int = 90,
        text: str = "",
        position: str = "bottom",
    ) -> str:
        """تعديل صورة على الديسك: resize / crop / rotate / grayscale / blur / sharpen / flip / text."""
        root = ctx.deps.settings.workspace_dir
        try:
            source = safe_join(root, path)
            target = safe_join(root / "images", _out_name("edit", ".png", out_name))
        except PathBlocked as exc:
            return f"مرفوض: {exc}"

        ok, message = edit_local(
            source,
            target,
            op,
            width=width or None,
            height=height or None,
            degrees=degrees,
            text=text,
            position=position,
        )
        if not ok:
            return message
        ctx.deps.db.add_attachment(ctx.deps.chat_id, str(target), kind="photo")
        return message

    @agent.tool
    def find_real_image(ctx: RunContext[AgentDeps], query: str, index: int = 0) -> str:
        """يجيب صورة حقيقية للموضوع من ويكيميديا كومنز، مع ترخيصها والنسبة.

        استخدمها قبل ما تخترع صورة. بعد كده عدّلها على الموضوع بـ edit_image.
        """
        root = ctx.deps.settings.workspace_dir
        path, message = fetch_image(query, ctx.deps.settings, out_dir=root / "images", index=index)
        if path is None:
            return message
        credit_path = Path(path).with_suffix(Path(path).suffix + ".credit.txt")
        credit_path.write_text(message, encoding="utf-8")
        ctx.deps.db.add_attachment(ctx.deps.chat_id, str(path), kind="photo")
        return f"{message}\n\nالمكان: {display_path(root, Path(path))}"

    @agent.tool
    def edit_image_ai(
        ctx: RunContext[AgentDeps], path: str, instruction: str, out_name: str = ""
    ) -> str:
        """تعديل صورة بالذكاء الاصطناعي (محتاج IMAGE_MODEL ومفتاح)."""
        root = ctx.deps.settings.workspace_dir
        try:
            source = safe_join(root, path)
            target = safe_join(root / "images", _out_name("edit-ai", ".png", out_name))
        except PathBlocked as exc:
            return f"مرفوض: {exc}"

        ok, message = edit_ai(instruction, source, target, ctx.deps.settings)
        if not ok:
            return message
        ctx.deps.db.add_attachment(ctx.deps.chat_id, str(target), kind="photo")
        return message

    @agent.tool
    def make_video(
        ctx: RunContext[AgentDeps],
        slides: list[dict],
        out_name: str = "",
        music: str = "",
    ) -> str:
        """يبني فيديو mp4 من صور ونص.

        slides: قايمة، كل عنصر {"image": "مسار"} أو {"text": "كلام"}، وممكن
        "seconds" لتحديد مدة السلايد.
        """
        root = ctx.deps.settings.workspace_dir
        try:
            target = safe_join(root / "videos", _out_name("video", ".mp4", out_name))
            music_path = safe_join(root, music) if music.strip() else None
        except PathBlocked as exc:
            return f"مرفوض: {exc}"

        # المسارات النسبية للصور بتتحوّل لمسارات كاملة
        prepared: list[dict] = []
        for slide in slides or []:
            item = dict(slide)
            if item.get("image"):
                try:
                    item["image"] = str(safe_join(root, str(item["image"])))
                except PathBlocked as exc:
                    return f"مرفوض: {exc}"
            prepared.append(item)

        ok, message = render_video(
            ctx.deps.settings, prepared, target, music=music_path
        )
        if not ok:
            return message
        ctx.deps.db.add_attachment(ctx.deps.chat_id, str(target), kind="video")
        return message

    @agent.tool
    def summarize_video(ctx: RunContext[AgentDeps], source: str, title: str = "") -> str:
        """يفرّغ فيديو (لينك أو ملف) ويكتب ملخص بأوقات وأجزاء مهمة.

        التفريغ محلي على الجهاز، مفيش رفع لأي خدمة برّه.
        """
        ok, message = summarize(ctx.deps.settings, source, title)
        return message

    @agent.tool
    def make_video_from_prompt(ctx: RunContext[AgentDeps], prompt: str, out_name: str = "") -> str:
        """توليد فيديو من وصف (مش موصول: hook لمزود مدفوع)."""
        root = ctx.deps.settings.workspace_dir
        try:
            target = safe_join(root / "videos", _out_name("gen", ".mp4", out_name))
        except PathBlocked as exc:
            return f"مرفوض: {exc}"
        ok, message = video_from_prompt(prompt, target, ctx.deps.settings)
        return message
