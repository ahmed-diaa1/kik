"""قناة تليجرام: long polling، من غير أي بورت مكشوف على اللابتوب.

الموافقة على أي كتابة (إيميل، مسودة، موعد) بتحصل من هنا بأمر /confirm،
مش من الموديل. والردود الصوتية والمرفقات بتتبعت بعد الرد النصي.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from .approvals import cancel_pending, execute_pending, format_pending
from . import multiuser
from .config import Settings
from .router import Router, RouterError
from .runner import finish_answer, format_stats, format_turns, run_turn
from .selfdev import approve
from .voice import make_voice_note
from .voice_chat import transcribe

log = logging.getLogger("kik.bot")

CHUNK = 3800
INBOX_POLL_SECONDS = 10


def chunks(text: str, size: int = CHUNK) -> list[str]:
    text = text or "(رد فاضي)"
    return [text[i : i + size] for i in range(0, len(text), size)]


def run_scout(scout, topic: str = "") -> str:
    """نداء الكشّاف من الشات: فجوات معروفة، أو موضوع يكتبه صاحب الحساب."""
    if scout is None:
        return "الكشّاف مش متاح في الوضع الحالي."
    clean = (topic or "").strip()
    if not clean:
        ok, text = scout.run()
        return text
    return scout.research(clean)


def run_bot(settings: Settings) -> None:
    settings.require_telegram()
    settings.ensure_dirs()

    from .agent_factory import build_agent, build_deps

    deps = build_deps(settings)
    agent = build_agent(settings)
    router = Router(settings)
    # في وضع تعدد المستخدمين: لكل شات deps بإعدادات مجلده المستقل
    deps_by_chat: dict[str, Any] = {}
    agent_by_chat: dict[str, Any] = {}

    def active_deps(chat_id: str):
        if not multiuser.enabled(settings):
            return deps
        if chat_id not in deps_by_chat:
            from dataclasses import replace as dc_replace

            from .agent_factory import build_deps as build_deps_for

            user_settings = multiuser.settings_for(settings, chat_id)
            deps_by_chat[chat_id] = dc_replace(build_deps_for(user_settings), chat_id=chat_id)
        return deps_by_chat[chat_id]

    def active_agent(chat_id: str):
        if not multiuser.enabled(settings):
            return agent
        if chat_id not in agent_by_chat:
            agent_by_chat[chat_id] = build_agent(multiuser.settings_for(settings, chat_id))
        return agent_by_chat[chat_id]
    if router.load_error:
        log.warning(router.load_error)
    lock = asyncio.Lock()
    state: dict[str, Any] = {}

    def turn(chat_id: str, text: str):
        active = active_deps(chat_id)
        history = active.db.load_history(chat_id)
        result = run_turn(active_agent(chat_id), active, router, chat_id, text, history=history)
        active.db.save_history(
            chat_id, result.messages, limit=settings.max_history_messages
        )
        return result

    def is_owner(update: Update) -> bool:
        user = update.effective_user
        return bool(user and multiuser.is_allowed(settings, user.id))

    async def deliver(bot, chat_id: int, text: str, user_text: str = "") -> None:
        for chunk in chunks(text):
            await bot.send_message(chat_id=chat_id, text=chunk)

        from .reply_mode import wants_voice

        send_voice, voice_reason = wants_voice(settings, user_text, text)
        if send_voice:
            note, note_message = await asyncio.to_thread(make_voice_note, text, settings)
            if note and note.exists():
                with note.open("rb") as handle:
                    if note.suffix == ".ogg":
                        await bot.send_voice(chat_id=chat_id, voice=handle)
                    else:
                        await bot.send_audio(chat_id=chat_id, audio=handle)
            else:
                log.info("الرد الصوتي ماتعملش: %s", note_message)
        else:
            log.info("مفيش فويس نوت: %s", voice_reason)

        for row in deps.db.pending_attachments(str(chat_id)):
            path = Path(row["path"])
            try:
                if path.exists():
                    with path.open("rb") as handle:
                        if row.get("kind") == "video":
                            await bot.send_video(chat_id=chat_id, video=handle)
                        else:
                            await bot.send_photo(chat_id=chat_id, photo=handle)
            except Exception:  # noqa: BLE001
                log.exception("المرفق ماتبعتش: %s", path)
            finally:
                deps.db.mark_attachment_sent(int(row["id"]))

    async def send(update: Update, text: str, user_text: str = "") -> None:
        await deliver(update.get_bot(), update.effective_chat.id, text, user_text=user_text)

    # ---------------- أوامر ----------------
    async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            await send(update, "البوت ده خاص. مش هرد على حد تاني.")
            return
        await send(
            update,
            "أهلاً. أنا كيك (Kik)، شغال على اللابتوب.\n"
            "ابعتلي أي حاجة.\n\n"
            "/reset  يمسح تاريخ المحادثة\n"
            "/jobs  الجوبات المتكررة\n"
            "/pending  إجراءات مستنية موافقتك\n"
            "/confirm <id>  يوافق وينفّذ\n"
            "/cancel <id>  يلغي\n"
            "/models  مين رد على كل دور\n"
            "/promises  وعودي المفتوحة\n"
            "/self  ملفي عن نفسي\n"
            "/review  اكتب مراجعة الأسبوع دلوقتي\n"
            "/routes  توزيع الموديلات على المهام\n"
            "/proposals  مقترحات تطوير نفسي\n"
            "/approve <id>  يوافق على تعديل عدّى الاختبارات\n"
            "/google  حالة ربط جوجل",
        )

    async def cmd_reset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            return
        deps.db.clear_history(str(update.effective_chat.id))
        await send(update, "التاريخ اتمسح. نبدأ من جديد.")

    async def cmd_jobs(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            return
        from .scheduler import format_jobs

        jobs = deps.scheduler.list() if deps.scheduler else []
        await send(update, format_jobs(jobs))

    async def cmd_pending(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            return
        await send(update, format_pending(deps.db.list_pending()))

    async def cmd_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            return
        args = context.args or []
        if not args:
            await send(update, "اكتب: /confirm act-xxxxxxxx")
            return
        ok, message = await asyncio.to_thread(
            execute_pending, settings, deps.db, args[0].strip(), deps.google
        )
        await send(update, ("اتعمل. " if ok else "مش هينفع. ") + message)

    async def cmd_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            return
        args = context.args or []
        if not args:
            await send(update, "اكتب: /cancel act-xxxxxxxx")
            return
        ok, message = cancel_pending(deps.db, args[0].strip())
        await send(update, message)

    async def cmd_models(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            return
        stats = deps.db.model_stats()
        recent = deps.db.recent_turns(limit=10)
        await send(update, "آخر الردود:\n" + format_turns(recent) + "\n\nالإحصائيات:\n" + format_stats(stats))

    async def cmd_routes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            return
        await send(update, router.table())

    async def cmd_promises(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            return
        if deps.promises is None:
            await send(update, "سجل الوعود مش متاح.")
            return
        text = deps.promises.format(status="open")
        stats = deps.promises.stats()
        await send(
            update,
            text + f"\n\nمفتوحة {stats.get('open', 0)} | اتنفذت {stats.get('done', 0)} "
            f"| اتلغت {stats.get('dropped', 0)}",
        )

    async def cmd_self(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            return
        from .agent_factory import identity_version

        if deps.self_model is None:
            await send(update, "ملف النفس مش متاح.")
            return
        text = deps.self_model.read()
        await send(
            update,
            f"(شخصية كيك: نسخة {identity_version(settings)})\n\n" + text[-3500:],
        )

    async def cmd_review(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            return
        from .scheduler import fire_weekly_review

        started = fire_weekly_review(str(settings.db_path), str(update.effective_chat.id))
        await send(
            update,
            "تمام، هكتب مراجعة الأسبوع دلوقتي وهتوصلك بعد شوية."
            if started
            else "مش قادر أبدأ المراجعة (مفيش شات).",
        )

    async def cmd_google(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            return
        from .google_auth import status as google_status

        await send(update, google_status(settings))

    async def cmd_proposals(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            return
        rows = deps.db.list_proposals(limit=10)
        if not rows:
            await send(update, "مفيش مقترحات تعديل.")
            return
        lines = [f"- {r['id']} | {r['status']} | {r['reason'][:70]}" for r in rows]
        await send(update, "\n".join(lines))

    async def cmd_approve(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            return
        args = context.args or []
        if not args:
            await send(update, "اكتب: /approve edit-xxxxxxxx")
            return
        ok, message = await asyncio.to_thread(approve, settings, args[0].strip())
        await send(update, ("اتعمل. " if ok else "مش هينفع. ") + message)

    async def cmd_mode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            return
        from .reply_mode import reply_mode_label

        await send(
            update,
            f"طريقة الرد: {reply_mode_label(settings)} (REPLY_MODE={settings.reply_mode})\n"
            f"لغة الرد: {reply_language_label(settings)} (REPLY_LANGUAGE={settings.reply_language})\n"
            f"الصوت مفتوح: {'أيوه' if settings.voice_replies else 'لأ'} (VOICE_REPLIES)\n\n"
            "غيّرها من .env واقفل البوت وافتحه: REPLY_MODE=auto|text|voice",
        )

    async def cmd_scout(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            return
        await context.bot.send_chat_action(
            chat_id=str(update.effective_chat.id), action=ChatAction.TYPING
        )
        topic = " ".join(context.args or []).strip()
        text = await asyncio.to_thread(run_scout, deps.scout, topic)
        await send(update, text)

    async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await cmd_start(update, context)

    # ---------------- صوت وصور من الموبايل ----------------
    async def on_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            await send(update, "البوت ده خاص. مش هرد على حد تاني.")
            return
        message = update.effective_message
        voice = message.voice or message.audio
        if voice is None:
            return
        chat_id = str(update.effective_chat.id)
        target_dir = settings.data_dir / "voice"
        target_dir.mkdir(parents=True, exist_ok=True)
        path = target_dir / f"tg-{voice.file_unique_id}.ogg"

        try:
            telegram_file = await voice.get_file()
            await telegram_file.download_to_drive(str(path))
        except Exception as exc:  # noqa: BLE001
            await send(update, f"مش قادر أنزّل التسجيل: {type(exc).__name__}")
            return

        from .followups import close_on_reply

        closed = close_on_reply(deps.db, chat_id)
        if closed:
            log.info("اتقفلت %s متابعة لأن الرد وصل", closed)

        await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
        text, note = await asyncio.to_thread(transcribe, path, settings)
        if not text:
            await send(update, note)
            return

        log.info("فويس نوت اتفّرغ (%s)", note)

        from .stt_bench import keep_sample

        try:
            await asyncio.to_thread(keep_sample, settings, path, text, note)
        except Exception:  # noqa: BLE001 - حفظ العيّنة مايوقفش الرد
            log.warning("حفظ عيّنة الصوت فشل", exc_info=True)
        from .readback import format_readback, needs_readback, store

        pending_store = store(settings)
        weak = "الثقة في التفريغ ضعيفة" in note
        mode = (settings.readback_mode or "auto").strip().lower()
        if mode != "off" and (mode == "always" or needs_readback(text, low_confidence=weak)):
            pending_store.save(chat_id, text, {"note": note})
            await send(update, format_readback(text, "محتاج أتأكد من التفريغ قبل ما أنفّذ."))
            return
        heard = f"(فهمت: {text})"
        if getattr(settings, "stt_show_cost", True) and "~$" in note:
            heard += f"\n{note}"
        await send(update, heard)
        async with lock:
            try:
                result = await asyncio.to_thread(turn, chat_id, text)
                answer = finish_answer(result.output, result, settings)
            except RouterError as exc:
                answer = f"مش عارف أرد دلوقتي. {exc}"
            except Exception as exc:  # noqa: BLE001
                log.exception("فشل تشغيل الوكيل على فويس نوت")
                answer = f"حصل خطأ: {type(exc).__name__}: {exc}"
        await send(update, answer, user_text=text)

    async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            await send(update, "البوت ده خاص. مش هرد على حد تاني.")
            return
        message = update.effective_message
        if not message.photo:
            return
        chat_id = str(update.effective_chat.id)
        uploads = settings.workspace_dir / "uploads"
        uploads.mkdir(parents=True, exist_ok=True)
        path = uploads / f"photo-{message.message_id}.jpg"

        try:
            telegram_file = await message.photo[-1].get_file()
            await telegram_file.download_to_drive(str(path))
        except Exception as exc:  # noqa: BLE001
            await send(update, f"مش قادر أنزّل الصورة: {type(exc).__name__}")
            return

        relative = str(path.relative_to(settings.workspace_dir)).replace("\\", "/")
        caption = (message.caption or "").strip()
        prompt = caption or (
            "بص على الصورة دي. لو فيها رسالة خطأ أو شاشة مشكلة، اقرا النص اللي فيها "
            "زي ما هو بالحرف، وبعدها قول السبب والحل. ولو مش واضح، قول إنه مش واضح "
            "واطلب صورة أوضح أو نسخة نصية من الرسالة."
        )
        prompt += f"\n(الصورة محفوظة في مساحة الشغل بالمسار: {relative})"

        from .followups import close_on_reply

        closed = close_on_reply(deps.db, chat_id)
        if closed:
            log.info("اتقفلت %s متابعة لأن الرد وصل", closed)

        await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
        async with lock:
            try:
                result = await asyncio.to_thread(turn, chat_id, prompt)
                answer = finish_answer(result.output, result, settings)
            except RouterError as exc:
                answer = f"مش عارف أرد دلوقتي. {exc}"
            except Exception as exc:  # noqa: BLE001
                log.exception("فشل تشغيل الوكيل على صورة")
                answer = f"حصل خطأ: {type(exc).__name__}: {exc}"
        await send(update, answer, user_text=caption)

    async def on_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """ملف PDF/DOCX/نص: بننزّله على الجهاز ونفهرسه، وبعدها تقدر تسأل عليه أوفلاين."""
        if not is_owner(update):
            await send(update, "البوت ده خاص. مش هرد على حد تاني.")
            return
        message = update.effective_message
        document = getattr(message, "document", None)
        if document is None:
            return

        name = Path(document.file_name or f"doc-{document.file_unique_id}").name
        target = settings.docs_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        size_mb = (document.file_size or 0) / (1024 * 1024)
        if size_mb > 25:
            await send(update, f"الملف كبير ({size_mb:.0f} ميجا). تليجرام نفسه بيحدد التحميل، ابعته أصغر.")
            return

        try:
            telegram_file = await document.get_file()
            await telegram_file.download_to_drive(str(target))
        except Exception as exc:  # noqa: BLE001
            await send(update, f"مش قادر أنزّل الملف: {type(exc).__name__}: {exc}")
            return

        from .doc_index import DocError, index_file

        await context.bot.send_chat_action(
            chat_id=str(update.effective_chat.id), action=ChatAction.TYPING
        )
        try:
            doc_id, chunks, note = await asyncio.to_thread(index_file, settings, target)
        except DocError as exc:
            await send(update, f"نزّلت الملف ({name}) بس مش هقدر أفهرسه: {exc}")
            return
        except Exception as exc:  # noqa: BLE001
            log.exception("فهرسة الملف فشلت")
            await send(update, f"الفهرسة فشلت: {type(exc).__name__}: {exc}")
            return

        caption = (message.caption or "").strip()
        header = f"{note}\nالملف: {name} (المعرّف: {doc_id})\nكل حاجة على الجهاز، والفهرسة تشتغل من غير نت."
        if not caption:
            await send(update, header + "\nاسألني عنه في أي وقت: (الملف: " + name + ")")
            return

        prompt = (
            f"صاحبك بعت ملف اسمه {name} (المعرّف {doc_id}) وسأل: {caption}\n"
            "استخدم ask_document على الملف ده، ورد بالمعلومة ومعاها الصفحة أو القسم. "
            "ولو الإجابة مش في الملف، قول كده صريح من غير ما تكمّل من عندك."
        )
        async with lock:
            try:
                result = await asyncio.to_thread(turn, chat_id, prompt)
                answer = finish_answer(result.output, result, settings)
            except RouterError as exc:
                answer = f"{header}\n\nمش عارف أرد دلوقتي. {exc}"
            except Exception as exc:  # noqa: BLE001
                log.exception("فشل تشغيل الوكيل على ملف")
                answer = f"{header}\n\nحصل خطأ: {type(exc).__name__}: {exc}"
        await send(update, answer, user_text=caption)

    # ---------------- رسايل ----------------
    async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_owner(update):
            await send(update, "البوت ده خاص. مش هرد على حد تاني.")
            log.warning("رسالة من حد مش صاحب الحساب: %s", update.effective_user)
            return
        text = (update.effective_message.text or "").strip()
        if not text:
            return
        chat_id = str(update.effective_chat.id)

        from .readback import store as readback_store

        verdict, pending = readback_store(settings).resolve(chat_id, text)
        if verdict == "yes" and pending is not None:
            text = pending.text
            await send(update, "تمام، بنفّذ.")
        elif verdict == "no" and pending is not None:
            await send(update, "خلاص، سيبتها. متعملش حاجة.")
            return
        elif verdict == "stale" and pending is not None:
            await send(update, f"الطلب ده («{pending.text[:60]}») بقاله وقت، سيبته. قوله تاني لو لسه عايزه.")
            return

        from .followups import close_on_reply

        closed = close_on_reply(deps.db, chat_id)
        if closed:
            log.info("اتقفلت %s متابعة لأن الرد وصل", closed)

        await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
        async with lock:
            try:
                result = await asyncio.to_thread(turn, chat_id, text)
                answer = finish_answer(result.output, result, settings)
                if result.fallback_used:
                    first = result.attempts[0].model
                    answer += f"\n\n(رد من {result.model} بعد ما {first} وقع)"
            except RouterError as exc:
                log.exception("كل الموديلات وقعت")
                answer = f"مش عارف أرد دلوقتي. {exc}"
            except Exception as exc:  # noqa: BLE001 - أي خطأ يرجع لصاحبه كنص
                log.exception("فشل تشغيل الوكيل")
                answer = f"حصل خطأ: {type(exc).__name__}: {exc}"
        await send(update, answer, user_text=text)

    # ---------------- صندوق الوارد (الجوبات) ----------------
    async def inbox_loop(application: Application) -> None:
        while True:
            try:
                for row in deps.db.pending_inbox():
                    async with lock:
                        try:
                            result = await asyncio.to_thread(
                                turn, str(row["chat_id"]), str(row["prompt"])
                            )
                            answer = finish_answer(result.output, result, settings)
                        except RouterError as exc:
                            answer = f"مش عارف أرد دلوقتي. {exc}"
                    await deliver(application.bot, int(row["chat_id"]), answer)
                    deps.db.mark_processed(int(row["id"]))
                from .followups import due_reasks, reask_text

                for followup in due_reasks(deps.db, settings):
                    deps.db.enqueue(
                        str(followup["chat_id"]), reask_text(str(followup["question"])), source="followup"
                    )
                    deps.db.mark_reasked(str(followup["id"]))
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("صندوق الوارد وقع، هجرب تاني بعد شوية")
            await asyncio.sleep(INBOX_POLL_SECONDS)

    async def post_init(application: Application) -> None:
        if deps.scheduler:
            deps.scheduler.start()
            created = deps.scheduler.ensure_default_jobs()
            if created:
                log.info("جوبات أساسية اتضافت: %s", ", ".join(created))
            log.info("المجدول اشتغل")
        state["inbox_task"] = asyncio.create_task(inbox_loop(application))

    async def post_shutdown(application: Application) -> None:
        task = state.get("inbox_task")
        if task:
            task.cancel()
        if deps.scheduler:
            deps.scheduler.shutdown()

    application = (
        Application.builder()
        .token(settings.telegram_token)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    application.add_handler(CommandHandler(["start", "help"], cmd_help))
    application.add_handler(CommandHandler("reset", cmd_reset))
    application.add_handler(CommandHandler("jobs", cmd_jobs))
    application.add_handler(CommandHandler("pending", cmd_pending))
    application.add_handler(CommandHandler("confirm", cmd_confirm))
    application.add_handler(CommandHandler("cancel", cmd_cancel))
    application.add_handler(CommandHandler("models", cmd_models))
    application.add_handler(CommandHandler("routes", cmd_routes))
    application.add_handler(CommandHandler("promises", cmd_promises))
    application.add_handler(CommandHandler("self", cmd_self))
    application.add_handler(CommandHandler("review", cmd_review))
    application.add_handler(CommandHandler("google", cmd_google))
    application.add_handler(CommandHandler("proposals", cmd_proposals))
    application.add_handler(CommandHandler("approve", cmd_approve))
    application.add_handler(CommandHandler(["mode", "language"], cmd_mode))
    application.add_handler(CommandHandler("scout", cmd_scout))
    application.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, on_voice))
    application.add_handler(MessageHandler(filters.PHOTO, on_photo))
    application.add_handler(MessageHandler(filters.Document.ALL, on_document))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))

    log.info("البوت شغال. سيب الشاشة مفتوحة، واقفله بـ Ctrl+C.")
    application.run_polling(drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)
