"""أوامر التشغيل: doctor / dryrun / chat / bot / jobs / memory / google / pending"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path


def _utf8_stdout() -> None:
    """العربي في الكونسول: ويندوز بالذات، وكمان لينكس اللي لغة نظامه مش UTF-8."""
    from .platform_support import enable_utf8

    enable_utf8()


def _ok(label: str, detail: str = "") -> bool:
    print(f"  [OK]   {label}" + (f" - {detail}" if detail else ""))
    return True


def _bad(label: str, detail: str = "") -> bool:
    print(f"  [FAIL] {label}" + (f" - {detail}" if detail else ""))
    return False


def _note(label: str, detail: str = "") -> None:
    print(f"  [--]   {label}" + (f" - {detail}" if detail else ""))


def cmd_doctor(settings) -> int:
    """بيفحص كل حاجة قبل ما تبدأ: البايثون، المكتبات، .env، الموديل، تليجرام، جوجل، الصوت، المجدول."""
    print("== فحص الإعداد ==")
    good = True

    version = ".".join(str(v) for v in sys.version_info[:3])
    good &= _ok("بايثون", version) if sys.version_info >= (3, 10) else _bad(
        "بايثون", f"{version} قديم، محتاج 3.10 أو أحدث"
    )

    for module in (
        "pydantic_ai",
        "telegram",
        "apscheduler",
        "sqlalchemy",
        "dotenv",
        "httpx",
        "googleapiclient",
        "google_auth_oauthlib",
    ):
        try:
            __import__(module)
            good &= _ok(f"مكتبة {module}")
        except Exception as exc:  # noqa: BLE001
            good &= _bad(f"مكتبة {module}", f"مش متسطبة: {exc}")

    env_file = Path(settings.repo_root) / ".env"
    good &= _ok(".env", str(env_file)) if env_file.exists() else _bad(
        ".env", "مش موجود. انسخ .env.example وسميه .env"
    )

    from .providers import describe, missing_key

    print(f"  الموديل: {describe(settings.model)}")
    problem = missing_key(settings.model)
    good &= _bad("مفتاح الموديل", problem) if problem else _ok("مفتاح الموديل", "تمام")

    if problem is None:
        try:
            from .providers import build_model

            build_model(settings.model, settings.ollama_base_url)
            good &= _ok("تجهيز الموديل")
        except Exception as exc:  # noqa: BLE001
            good &= _bad("تجهيز الموديل", str(exc))

    # ---- الراوتر ----
    from .router import Router, RouterError

    router = Router(settings)
    if router.load_error:
        _note("routes.json", router.load_error)
    else:
        _note("routes.json", str(router.config_path))
    try:
        plan = router.plan("", forced_route="general")
        good &= _ok("الراوتر", " -> ".join(plan.models))
    except RouterError as exc:
        good &= _bad("الراوتر", str(exc))

    if settings.telegram_token:
        looks_ok = ":" in settings.telegram_token and len(settings.telegram_token) > 30
        good &= _ok("توكن تليجرام", "شكله صح") if looks_ok else _bad(
            "توكن تليجرام", "شكله مش صح، هاته من BotFather تاني"
        )
    else:
        good &= _bad("توكن تليجرام", "فاضي (مش مطلوب لو هتشتغل dryrun بس)")

    good &= _ok("آي دي صاحب البوت", str(settings.owner_ids)) if settings.owner_ids else _bad(
        "آي دي صاحب البوت", "فاضي. هاته من @userinfobot"
    )

    # ---- جوجل (اختياري) ----
    from .google_auth import status as google_status

    google_text = google_status(settings)
    if not settings.google_configured:
        _note("جوجل", google_text)
    elif settings.google_token_path.exists():
        good &= _ok("جوجل", google_text)
    else:
        _note("جوجل", google_text)

    # ---- الصوت ----
    if settings.voice_replies:
        from .voice import ffmpeg_available

        backend = settings.voice_backend
        if backend == "edge":
            try:
                import edge_tts  # noqa: F401

                good &= _ok("الردود الصوتية", f"محرك edge، صوت {settings.voice_name}")
            except Exception:  # noqa: BLE001
                good &= _bad("الردود الصوتية", "edge-tts مش متسطب: pip install -r requirements.txt")
        elif backend == "openai":
            has_key = bool((os.getenv("OPENAI_API_KEY") or "").strip())
            good &= _ok("الردود الصوتية", "محرك openai") if has_key else _bad(
                "الردود الصوتية", "OPENAI_API_KEY ناقص"
            )
        else:
            _note("الردود الصوتية", f"المحرك {backend}")

        if ffmpeg_available(settings):
            good &= _ok("ffmpeg", settings.ffmpeg_path)
        else:
            _note("ffmpeg", "مش موجود: الصوت هيتبعت mp3 كملف مش فويس نوت")
    else:
        _note("الردود الصوتية", "مقفولة (VOICE_REPLIES=false)")

    # ---- الصور ----
    if (settings.image_model or "none").lower() == "none":
        _note("توليد الصور", "مقفول (IMAGE_MODEL=none)")
    else:
        _note("توليد الصور", settings.image_model)

    # ---- الحاجات المحلية ----
    from .camera import cv2_available
    from .video import ffmpeg_available
    from .voice_chat import mic_available

    _note("الكاميرا", "opencv متسطب" if cv2_available() else "opencv مش متسطب (requirements-vision.txt)")
    mic_ok, mic_why = mic_available()
    _note("الميكروفون", "تمام" if mic_ok else mic_why[:80])
    _note("ffmpeg (فيديو وصوت)", settings.ffmpeg_path if ffmpeg_available(settings) else "مش موجود")

    # ---- البحث والكشّاف ----
    _note(
        "كشّاف المصادر",
        f"كل {settings.scout_cron}" if (settings.scout_cron or "").strip() else "مقفول (SCOUT_CRON فاضي)",
    )
    _note(
        "GitHub API",
        "بمفتاح (5000/ساعة، 30 بحث/دقيقة)" if (settings.github_token or "").strip()
        else "من غير مفتاح (60/ساعة، 10 بحث/دقيقة)",
    )
    _note("فحص الشكل", "مفتوح" if settings.quality_gate else "مقفول (QUALITY_GATE=false)")
    try:
        from .meeting_backends import playwright_available

        pw_ok, pw_why = playwright_available()
        _note("الاجتماعات (متصفح)", "playwright متسطب" if pw_ok else pw_why[:70])
    except Exception:  # noqa: BLE001
        _note("الاجتماعات (متصفح)", "مش متاح")
    _note("لغة الرد", f"{settings.reply_language} | طريقة الرد: {settings.reply_mode}")

    # ---- المستندات ----
    from .docx_engine import status as docx_status
    from .pdf_engine import status as pdf_status

    pdf = pdf_status()
    word = docx_status()
    _note("PDF (Chromium)", "جاهز" if pdf["available"] else pdf["note"])
    _note("Word (docx)", "جاهز" if word["available"] else word["note"])

    from .slides_sheets import status as deck_status

    decks = deck_status()
    _note("PowerPoint (pptx)", "جاهز" if decks["pptx"] else decks["pptx_note"])
    _note("Excel (xlsx)", "جاهز" if decks["xlsx"] else decks["xlsx_note"])

    # ---- الصوت المحلي (Piper) ----
    from .audio_local import status as audio_status

    audio = audio_status(settings)
    if audio["tts"] and audio["voice_ready"]:
        _note("صوت محلي (Piper)", f"{audio['voice']} جاهز — يشتغل أوفلاين")
    elif audio["tts"]:
        _note("صوت محلي (Piper)", audio["voice_note"])
    else:
        _note("صوت محلي (Piper)", audio["tts_note"])
    _note("تقسيم المتكلمين", audio["diarization_note"] if not audio["diarization"] else "جاهز")

    # ---- التفريغ المحلي ----
    from .stt_local import status as stt_status

    stt = stt_status(settings)
    if stt["available"]:
        loaded = " (محمّل في الرام)" if stt["loaded"] else ""
        _note("تفريغ الصوت (محلي)", f"faster-whisper {stt['model']}{loaded} | {stt['dir']}")
    else:
        _note("تفريغ الصوت (محلي)", stt["note"])

    from .stt_cloud import status as cloud_stt_status

    cloud = cloud_stt_status(settings)
    if cloud["ready"]:
        _note(
            "تفريغ الصوت (مزود)",
            f"{cloud['model']} | ~${cloud['per_minute']:.4f}/دقيقة | "
            f"سقف {cloud['max_seconds'] / 60:.0f} دقيقة/تسجيل | "
            f"ffmpeg: {'موجود' if cloud['ffmpeg'] else 'مش موجود'}",
        )
    else:
        _note("تفريغ الصوت (مزود)", "مفيش مفتاح جوجل (GEMINI_API_KEY) — هيستخدم المسار المحلي")

    # ---- النظام ----
    from .platform_support import format_check

    print("\n-- النظام --")
    print(format_check())

    # ---- الشراء ----
    _note("الشراء", "مقفول (الافتراضي)" if not settings.enable_purchases else "مفتوح في الإعدادات")

    try:
        import subprocess

        result = subprocess.run(["git", "--version"], capture_output=True, text=True, timeout=10)
        good &= _ok("git", result.stdout.strip()) if result.returncode == 0 else _bad(
            "git", "مش متسطّب (الذاكرة هتشتغل من غير commits)"
        )
    except Exception:  # noqa: BLE001
        _bad("git", "مش موجود")

    try:
        settings.ensure_dirs()
        probe = settings.data_dir / ".probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        good &= _ok("مجلد البيانات", str(settings.data_dir))
    except Exception as exc:  # noqa: BLE001
        good &= _bad("مجلد البيانات", str(exc))

    try:
        from .scheduler import JobScheduler

        scheduler = JobScheduler(settings)
        scheduler.start()
        scheduler.shutdown()
        good &= _ok("المجدول + SQLite")
    except Exception as exc:  # noqa: BLE001
        good &= _bad("المجدول + SQLite", str(exc))

    # ---- الأوفلاين: إيه اللي شغال من غير نت دلوقتي ----
    print("\n-- الوضع الأوفلاين --")
    from .offline import summary as offline_summary

    print(offline_summary(settings))

    print("\nالنتيجة:", "كل حاجة تمام" if good else "فيه حاجات محتاجة تتظبط (شوف FAIL فوق)")
    return 0 if good else 1


def cmd_doc(settings, action: str, target: str = "", document: str = "") -> int:
    """أسئلة على الملفات: add / ask / list / drop."""
    from .doc_index import DocError, format_citations, open_index

    index = open_index(settings)
    if action == "add":
        if not target:
            print("اكتب مسار الملف: run.py doc add <path>")
            return 2
        try:
            doc_id, chunks, message = index.add(Path(target).expanduser())
        except DocError as exc:
            print(f"مش هينفع: {exc}")
            return 1
        print(f"{message}\nالمعرّف: {doc_id}")
        return 0

    if action == "ask":
        if not target:
            print('اكتب السؤال: run.py doc ask "السؤال" [--doc اسم]')
            return 2
        citations = index.search(target, doc=document, limit=5)
        print(format_citations(citations, target))
        return 0

    if action == "list":
        rows = index.docs()
        if not rows:
            print("مفيش ملفات مفهرسة.")
            return 0
        for row in rows:
            pages = f"، {row.pages} صفحة" if row.pages else ""
            print(f"- {row.name} ({row.chunks} جزء{pages}) | {row.id} | {row.path}")
        return 0

    if action == "drop":
        if not target:
            print("اكتب المعرّف: run.py doc drop <id>")
            return 2
        ok = index.remove(target)
        print("اتشال من الفهرس." if ok else "مفيش ملف بالمعرّف ده.")
        return 0 if ok else 1

    print("الأوامر: add / ask / list / drop")
    return 2


def cmd_setup(settings, assume_yes: bool = False, groups: str = "") -> int:
    """تسطيب من أمر واحد: فحص، تثبيت الناقص، المفتاحين، وخطوات تليجرام."""
    from .setup_cmd import (
        MODEL_CHOICES,
        OPTIONAL_GROUPS,
        build_plan,
        env_content,
        first_tries,
        ask_secret,
        mask,
        run_install,
        telegram_steps,
        write_env,
    )

    root = Path(settings.repo_root)
    print("== 1) فحص الجهاز ==")
    wanted: list[str] = []
    if groups:
        wanted = [f"requirements-{name.strip()}.txt" for name in groups.split(",") if name.strip()]
    elif not assume_yes:
        print("المجموعات الاختيارية (اكتب أرقام مفصولة بفاصلة، أو Enter للكل):")
        for index, (filename, label) in enumerate(OPTIONAL_GROUPS, start=1):
            print(f"  {index}. {label}")
        answer = input("> ").strip()
        if answer:
            picked = {int(part) for part in answer.replace(" ", "").split(",") if part.isdigit()}
            wanted = [
                filename
                for index, (filename, _label) in enumerate(OPTIONAL_GROUPS, start=1)
                if index in picked
            ]
        else:
            wanted = [filename for filename, _label in OPTIONAL_GROUPS]
    else:
        wanted = [filename for filename, _label in OPTIONAL_GROUPS]

    plan = build_plan(root, want_groups=wanted)
    for line in plan.steps:
        print("  " + line)
    for warning in plan.warnings:
        print("  ⚠️ " + warning)

    print("\n== 2) تثبيت الناقص ==")
    if plan.installs:
        if not assume_yes:
            print("هشغّل: pip install -r " + " -r ".join(plan.installs))
            if input("نكمل؟ (y/n) ").strip().lower() not in {"y", "yes", "نعم", "ايوة", "أيوه"}:
                print("اتخطى التثبيت.")
                plan.installs = []
        if plan.installs:
            ok, log = run_install(root, plan.installs)
            for line in log[-6:]:
                print("  " + line)
            if not ok:
                print("  التثبيت ماقفلش تمام. شوف الرسالة فوق وأعد الأمر.")
    else:
        print("  مفيش حاجة ناقصة.")

    print("\n== 3) المفاتيح ==")
    env_file = root / ".env"
    base = env_file.read_text(encoding="utf-8") if env_file.exists() else (
        (root / ".env.example").read_text(encoding="utf-8") if (root / ".env.example").exists() else ""
    )
    model = settings.model
    key_name = ""
    key_value = ""
    if not assume_yes:
        print("اختار الموديل:")
        for index, (_key, label, _name, _model) in enumerate(MODEL_CHOICES, start=1):
            print(f"  {index}. {label}")
        for attempt in range(3):
            choice = input("> ").strip()
            if choice.isdigit() and 1 <= int(choice) <= len(MODEL_CHOICES):
                _key, _label, key_name, model = MODEL_CHOICES[int(choice) - 1]
                break
            print("  اختيار مش مفهوم. اكتب رقم من 1 لـ4 (Enter لو مش متأكد = Gemini).")
            if attempt == 2:
                _key, _label, key_name, model = MODEL_CHOICES[0]
                print("  ماخدتش اختيار، فمشيت على Gemini.")
                break
        if key_name:
            key_value = ask_secret(f"حط {key_name} (مش هيظهر على الشاشة): ")
        token = input("TELEGRAM_BOT_TOKEN (سيبه فاضي لو هتحطه بعدين): ").strip()
        owner = input("OWNER_TELEGRAM_ID: ").strip()
    else:
        token = ""
        owner = ",".join(str(value) for value in settings.owner_ids)

    if base or key_value or token:
        content = env_content(
            base,
            model=model,
            key_name=key_name,
            key_value=key_value,
            bot_token=token,
            owner_id=owner,
        )
        write_env(env_file, content)
        print(f"  اتكتب {env_file}")
        if key_value:
            print(f"  {key_name} = {mask(key_value)}")
        if token:
            print(f"  TELEGRAM_BOT_TOKEN = {mask(token)}")
        if model in {"", "stub"}:
            print("  ⚠️ لسه على الموديل الوهمي (stub): البوت هيرد بنصوص ثابتة، مش بموديل حقيقي.")
            print("     شغّل `python run.py setup` تاني وحط المفتاح، أو عدّل AGENT_MODEL في .env.")
        elif key_name and not key_value:
            print(f"  ⚠️ {key_name} فاضي، فالموديل {model} مش هيشتغل. حطه في .env أو شغّل setup تاني.")
        if not token:
            print("  ⚠️ TELEGRAM_BOT_TOKEN فاضي، فالبوت مش هيقوم. حطه في .env الأول.")

    print("\n== 4) اللي بعده ==")
    print(telegram_steps(owner))
    print(first_tries())
    try:
        import playwright  # noqa: F401

        print("خطوة واحدة اختيارية: لو عايز يقرا PDF ويحوّل Word لملف مظبوط، نزّل المتصفح مرة واحدة:")
        print("  python -m playwright install chromium")
    except Exception:  # noqa: BLE001
        pass
    return 0


def cmd_teach(settings, action: str = "list", *rest: str) -> int:
    """التعليم: list / show <الموضوع> / done <الموضوع> <رقم>."""
    from .teach import complete_step, format_course, format_topics, store

    if action == "show":
        if not rest:
            print(format_topics(settings))
            return 2
        course = store(settings).get(rest[0])
        if course is None:
            print(f"مفيش خطة باسم {rest[0]}")
            return 1
        print(format_course(course))
        return 0
    if action == "done":
        if len(rest) < 2 or not rest[1].isdigit():
            print("الصيغة: run.py teach done <الموضوع> <رقم الدرس>")
            return 2
        _, message = complete_step(settings, rest[0], int(rest[1]))
        print(message)
        return 0
    print(format_topics(settings))
    return 0


def cmd_users(settings) -> int:
    """المستخدمين المسموحين وحالة العزل."""
    from .multiuser import format_users, isolation_report

    print(format_users(settings))
    print(isolation_report(settings))
    return 0


def cmd_undo(settings, action: str = "last") -> int:
    """الرجوع: last (يرجّع آخر حاجة) أو log (يعرض السجل)."""
    from .undo import format_log, undo_last

    if action == "log":
        print(format_log(settings))
        return 0
    ok, message = undo_last(settings)
    print(message)
    return 0 if ok else 1


def cmd_competitor(settings, action: str = "list", *rest: str) -> int:
    """مراقبة المنافسين: list / add <لينك> [اسم] / check / remove <اسم>."""
    from .competitor import add, check_all, format_watches, remove

    if action == "add":
        if not rest:
            print('الصيغة: run.py competitor add <لينك> ["اسم"] ["كلمات"]')
            return 2
        ok, message = add(
            settings,
            rest[0],
            name=rest[1] if len(rest) > 1 else "",
            keywords=rest[2] if len(rest) > 2 else "",
        )
        print(message)
        return 0 if ok else 1
    if action == "remove":
        if not rest:
            print("الصيغة: run.py competitor remove <الاسم أو اللينك>")
            return 2
        ok, message = remove(settings, rest[0])
        print(message)
        return 0 if ok else 1
    if action == "check":
        report, _ = check_all(settings)
        print(report)
        return 0
    print(format_watches(settings))
    return 0


def cmd_profession(settings, action: str = "show", *rest: str) -> int:
    """ملف المهنة: show / set <الدور> [المجال] [المستوى]."""
    from .profession import format_profile, update

    if action == "set":
        if not rest:
            print('الصيغة: run.py profession set "مهندس مدني" "إنشاءات" "خبير"')
            return 2
        role = rest[0]
        domain = rest[1] if len(rest) > 1 else ""
        level = rest[2] if len(rest) > 2 else ""
        update(settings, role=role, domain=domain, level=level)
        print(format_profile(settings))
        return 0
    print(format_profile(settings))
    return 0


def cmd_book(settings, action: str = "report", *rest: str) -> int:
    """دفتر الشغل: report / presets / use / sale / expense / stock / metric."""
    from .ledger_book import book, format_presets, period_bounds

    shelf = book(settings)
    if action == "presets":
        print(format_presets(settings))
        return 0
    if action == "use":
        ok, message = shelf.use_preset(rest[0] if rest else "", settings)
        print(message)
        return 0 if ok else 1
    if action == "report":
        start, end = period_bounds(rest[0] if rest else "الشهر")
        print(shelf.report(start, end, settings))
        return 0
    if action in {"sale", "expense", "stock", "metric"}:
        if len(rest) < 2:
            print(f'الصيغة: run.py book {action} "<الصنف>" <المبلغ أو الكمية> [الوحدة]')
            return 2
        item, value = rest[0], rest[1]
        unit = rest[2] if len(rest) > 2 else ""
        try:
            number = float(value)
        except ValueError:
            print("المبلغ/الكمية لازم يكون رقم.")
            return 2
        if action == "sale":
            shelf.add("sale", item, amount=number, unit=unit)
        elif action == "expense":
            shelf.add("expense", item, amount=number, unit=unit)
        elif action == "stock":
            shelf.add("stock", item, qty=number, unit=unit)
        else:
            shelf.add("metric", item, qty=number, unit=unit)
        print(f"اتسجل {action}: {item} {number:g} {unit}".strip())
        return 0
    print("الأوامر: report / presets / use / sale / expense / stock / metric")
    return 2


def cmd_spend(settings, action: str = "report", amount: str = "") -> int:
    """سقف الصرف: report / set <رقم> / undo."""
    from dataclasses import replace

    from .spend import ledger

    if action == "set":
        try:
            limit = float(amount)
        except ValueError:
            print("الصيغة: run.py spend set 500")
            return 2
        env_file = Path(settings.repo_root) / ".env"
        try:
            text = env_file.read_text(encoding="utf-8") if env_file.exists() else ""
            line = f"DAILY_SPEND_LIMIT={limit:g}"
            if re.search(r"^DAILY_SPEND_LIMIT=.*$", text, re.MULTILINE):
                text = re.sub(r"^DAILY_SPEND_LIMIT=.*$", line, text, flags=re.MULTILINE)
            else:
                text = (text.rstrip() + "\n" + line + "\n") if text else line + "\n"
            env_file.write_text(text, encoding="utf-8")
        except OSError as exc:
            print(f"مش قادر أكتب في .env: {exc}")
            return 1
        active = replace(settings, daily_spend_limit=limit)
        print(f"اتحفظ سقف الصرف اليومي: {limit:g} {active.spend_currency} (في .env).")
        print(ledger(active).report())
        return 0
    if action == "undo":
        ok, message = ledger(settings).undo_last()
        print(message)
        return 0 if ok else 1
    print(ledger(settings).report())
    return 0


def cmd_study(settings, action: str = "due", target: str = "", grade: str = "") -> int:
    """المذاكرة: due / add / grade / stats / make."""
    from .study import cards_from_document, format_due, store

    shelf = store(settings)
    if action == "due":
        print(format_due(shelf.due(limit=20)))
        return 0
    if action == "stats":
        stats = shelf.stats()
        print(f"إجمالي {stats['total']} | مستحق {stats['due']} | أخطاء {stats['lapses']}")
        for name, count in stats["decks"].items():
            print(f"- {name}: {count}")
        return 0
    if action == "add":
        if "|" not in target:
            print('الصيغة: run.py study add "السؤال | الإجابة"')
            return 2
        front, back = target.split("|", 1)
        card_id = shelf.add("عام", front, back)
        print(f"اتضاف كارت رقم {card_id}.")
        return 0
    if action == "grade":
        if not target.isdigit():
            print('الصيغة: run.py study grade <رقم الكارت> [again|hard|good|easy]')
            return 2
        _, message = shelf.review(int(target), grade or "good")
        print(message)
        return 0
    if action == "make":
        added, message = cards_from_document(settings, target)
        print(message)
        return 0 if added else 1
    print("الأوامر: due / add / grade / stats / make")
    return 2


def cmd_brief(settings) -> int:
    """موجز الصبح زي ما هيتبعت."""
    from .brief import build_brief

    print(build_brief(settings))
    return 0


def cmd_timetable(settings, path: str = "") -> int:
    """عرض الجدول، أو استيراده من ملف نصي."""
    from .timetable import parse_entries, store

    table = store(settings)
    if path:
        text = Path(path).expanduser().read_text(encoding="utf-8")
        entries = parse_entries(text)
        if not entries:
            print("مفيش محاضرات واضحة في الملف. سطر لكل محاضرة: السبت 10:00-11:30 شبكات في قاعة 4")
            return 1
        count = table.replace(entries)
        print(f"اتحفظ {count} محاضرة.")
    print(table.format())
    return 0


def cmd_voice_download(settings) -> int:
    """بينزّل صوت Piper العربي مرة واحدة (بعد كده بيشتغل أوفلاين)."""
    from .audio_local import download_voice, status

    ok, message = download_voice(settings)
    print(message)
    info = status(settings)
    print(f"المحرك: {info['tts_note']} | الصوت: {info['voice']} | مجلد: {info['dir']}")
    return 0 if ok else 1


def cmd_stt_samples(settings) -> int:
    """التسجيلات الحقيقية المحفوظة للمقارنة."""
    from .stt_bench import format_samples

    print(format_samples(settings))
    return 0


def cmd_stt_compare(settings, models: str = "", limit: int = 5) -> int:
    """يقارن موديلات التفريغ على تسجيلات صاحب الحساب الحقيقية."""
    from .stt_bench import compare

    picked = [part.strip() for part in (models or "").split(",") if part.strip()]
    if not picked:
        picked = [settings.whisper_model, settings.whisper_model_small]
    print(compare(settings, picked, limit=limit))
    return 0


def cmd_stt(settings, path: str, backend: str = "") -> int:
    """يفرّغ تسجيل ويقول المسار اللي اشتغل والتكلفة."""
    from dataclasses import replace

    from .stt_cloud import status as cloud_stt_status
    from .voice_chat import transcribe

    target = Path(path).expanduser()
    if not target.exists():
        print(f"مفيش ملف بالمسار ده: {target}")
        return 1
    if backend:
        settings = replace(settings, stt_backend=backend)

    info = cloud_stt_status(settings)
    print(f"الملف: {target.name} ({target.stat().st_size / 1024:.0f} كيلو)")
    print(
        f"المسار: {settings.stt_backend} | الموديل: {info['model'] or '(مفيش مفتاح)'} | "
        f"ffmpeg: {'موجود' if info['ffmpeg'] else 'مش موجود'}"
    )
    text, note = transcribe(target, settings)
    print(note)
    if not text:
        return 1
    print()
    print(text)
    return 0


def cmd_stt_usage(settings, days: int = 30) -> int:
    """كام دقيقة صوت اترفّغت وكام كلّفت."""
    from .stt_cloud import format_usage

    print(format_usage(settings, days))
    return 0


def cmd_offline(settings, drain: bool = False) -> int:
    """حالة الأوفلاين: إيه اللي شغال، وإيه اللي مستني في الطابور."""
    from .offline import capabilities, drain_now, format_queue

    if drain:
        print(drain_now(settings))
        return 0
    for name, ok, note in capabilities(settings):
        mark = "OK  " if ok else "لأ  "
        print(f"  {mark} {name}: {note}")
    print()
    print(format_queue(settings))
    return 0


def cmd_dryrun(settings, smoke_only: bool = False) -> int:
    from .dryrun import run_demo, smoke

    if smoke_only:
        ok, detail = smoke(settings)
        print(("smoke OK - " if ok else "smoke FAIL - ") + detail)
        return 0 if ok else 1
    return run_demo(settings, include_gate=True)


def cmd_chat(settings) -> int:
    from dataclasses import replace

    from .agent_factory import build_agent, build_deps
    from .approvals import cancel_pending, execute_pending, format_pending
    from .router import Router, RouterError
    from .runner import finish_answer, run_turn

    deps = build_deps(settings)
    if deps.scheduler:
        deps.scheduler.start()
    agent = build_agent(settings)  # الوكيل الكامل: أساس، وبيتبدل لو السؤال بسيط
    router = Router(settings)
    history: list = []
    print("شات محلي. اكتب 'خروج' عشان تطلع. أوامر: pending / confirm <id> / cancel <id>")
    print("تحط #writing أو #code أو #long أو #general في أول الرسالة تختار المسار بنفسك.")
    try:
        while True:
            try:
                line = input("انت> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if line in {"خروج", "exit", "quit"}:
                break
            if not line:
                continue
            if line == "pending":
                print(format_pending(deps.db.list_pending()))
                continue
            if line.startswith("confirm "):
                ok, message = execute_pending(settings, deps.db, line.split(" ", 1)[1], deps.google)
                print(("اتعمل. " if ok else "مش هينفع. ") + message)
                continue
            if line.startswith("cancel "):
                _, message = cancel_pending(deps.db, line.split(" ", 1)[1])
                print(message)
                continue

            try:
                from .followups import close_on_reply

                close_on_reply(deps.db, "local")
                from .agent_factory import build_agent_for
                from .runner import stream_turn

                # سؤال بسيط = موديل أصغر (لو FAST_MODEL متظبط) وأدوات أقل
                turn_agent = build_agent_for(settings, line)
                streamed = stream_turn(turn_agent, deps, line)
                if streamed is not None:
                    print()
                    turn = streamed
                else:
                    turn = run_turn(turn_agent, deps, router, "local", line, history=history)
            except RouterError as exc:
                print(f"مش عارف أرد: {exc}")
                continue
            history = list(turn.messages)[-settings.max_history_messages :]
            print(f"[{turn.summary()}]")
            print(f"\nكيك> {finish_answer(turn.output, turn, settings)}\n")
    finally:
        if deps.scheduler:
            deps.scheduler.shutdown()
    return 0


def cmd_improve(settings, action: str = "goal", rest: list[str] | None = None) -> int:
    """تطوير النفس: اقتراح من هدف، بوابة اختبارات، وموافقة صريحة."""
    from .selfdev import approve, propose_from_goal

    rest = rest or []
    if action == "approve":
        if not rest:
            print("الصيغة: run.py improve approve <رقم الاقتراح>")
            return 2
        ok, message = approve(settings, rest[0])
        print(message)
        return 0 if ok else 1
    goal = " ".join(rest).strip()
    if not goal:
        print('الصيغة: run.py improve "الهدف اللي عايز أحسنه"')
        return 2
    from .agent_factory import build_deps

    deps = build_deps(settings, with_scheduler=False)
    proposal = propose_from_goal(settings, goal, deps=deps)
    print(proposal.message())
    return 0 if proposal.gate_passed else 1


def cmd_learn(settings, action: str = "list", rest: list[str] | None = None) -> int:
    """التعلّم الذاتي: يبحث عن موضوع، يكتب مهارة، وتفضل مستنية موافقة."""
    from .learn import approve, learn_topic, list_pending, reject

    rest = rest or []
    if action == "list":
        rows = list_pending(settings)
        print("\n".join(f"- {path.stem}" for path in rows) if rows else "مفيش مهارات مستنية.")
        return 0
    if action in {"approve", "reject"}:
        if not rest:
            print(f"الصيغة: run.py learn {action} <اسم>")
            return 2
        ok, message = (approve if action == "approve" else reject)(settings, rest[0])
        print(message)
        return 0 if ok else 1
    topic = " ".join(rest).strip()
    if not topic:
        print('الصيغة: run.py learn "الموضوع اللي عايز أتعلمه"')
        return 2
    from .agent_factory import build_deps

    deps = build_deps(settings, with_scheduler=False)
    learned = learn_topic(settings, topic, deps=deps)
    print(learned.message())
    return 0


def cmd_sources(settings, action: str = "", rest: list[str] | None = None, from_file: str = "") -> int:
    """قراءة مصادر: كل لينك أو ملف بيتقرا لوحده، واللي يفشل بيتقال سببه."""
    from .sources import ingest, list_pending_notes, refs_from_text

    rest = list(rest or [])
    if action == "list":
        rows = list_pending_notes(settings)
        print("\n".join(f"- {path.stem}" for path in rows) if rows else "مفيش ملاحظات مصادر مستنية.")
        return 0

    refs: list[str] = []
    if action:
        refs.append(action)
    refs.extend(rest)
    if from_file:
        path = Path(from_file).expanduser()
        if not path.exists():
            print(f"مفيش ملف بالمسار ده: {path}")
            return 2
        refs.extend(refs_from_text(path.read_text(encoding="utf-8", errors="replace")))
    if not refs:
        print('الصيغة: run.py sources <لينك أو مسار ملف> [...]  |  run.py sources --from-file refs.txt')
        return 2

    from .agent_factory import build_deps

    deps = build_deps(settings, with_scheduler=False)
    report = ingest(settings, refs, deps=deps)
    print(report.message())
    return 0 if report.kept else 1


def cmd_followup(settings) -> int:
    """المتابعات المفتوحة: أسئلة كيك سألها ومستني رد."""
    from .db import Database
    from .followups import format_open

    db = Database(settings.db_path)
    db.init()
    chat_id = str(settings.owner_ids[0]) if settings.owner_ids else "local"
    print(format_open(db, chat_id))
    return 0


def cmd_notify(settings, text: str) -> int:
    """بيبعت رسالة لتليجرام صاحبه — بيختبر الإرسال من غير البوت."""
    from .notify import send_telegram

    ok, message = send_telegram(settings, text)
    print(message)
    return 0 if ok else 1


def cmd_crew(settings, task: str) -> int:
    """بيمشي ثلاثة أدوار: باحث، كاتب، مراجع، وبيطبع شغل كل واحد."""
    from .agent_factory import build_deps
    from .crew import run_crew

    deps = build_deps(settings, with_scheduler=False)
    result = run_crew(settings, task, deps)
    for name, output in result.steps:
        print(f"\n== {name} ==")
        print(output.strip()[:1500])
    print("\n== النهائي ==")
    print(result.final.strip())
    return 0


def cmd_design(settings, action: str = "show") -> int:
    """DESIGN.md: show أو check أو path."""
    from .design import check, design_path, format_design, load_design

    path = design_path(settings)
    if path is None:
        print("مفيش DESIGN.md. حط ملف في design/DESIGN.md أو data/personal/design/DESIGN.md")
        return 1
    design = load_design(settings)
    if action == "path":
        print(f"{path} ({design.source if design else '؟'})")
        return 0
    if design is None:  # pragma: no cover - الملف اتقرا فوق
        print("الملف موجود بس مش بيتقرا")
        return 1
    if action == "check":
        findings = check(design)
        if not findings:
            print("مفيش ملاحظات. الملف سليم.")
            return 0
        for item in findings:
            print(item.line())
        errors = [item for item in findings if item.severity == "error"]
        warnings = [item for item in findings if item.severity == "warning"]
        print(f"\n{len(errors)} خطأ، {len(warnings)} تحذير")
        return 1 if errors else 0
    if action in {"show", ""}:
        print(format_design(design))
        return 0
    print("الصيغة: run.py design show | check | path")
    return 2


def cmd_skill(settings, action: str = "list", name: str | None = None) -> int:
    """المهارات: list / show <اسم> / check (معايير الإنجاز)."""
    from .skills import get_skill, load_skills

    if action == "check":
        skills = load_skills(settings)
        if not skills:
            print("مفيش مهارات.")
            return 1
        missing = []
        for skill in skills:
            count = len(skill.criteria)
            mark = "OK  " if count else "MISS"
            print(f"{mark} {skill.name} [{skill.source}]: {count} معيار")
            if not count:
                missing.append(skill.name)
        if missing:
            print(f"\n{len(missing)} مهارة من غير معايير إنجاز: {'، '.join(missing)}")
            return 1
        print(f"\nكل المهارات ({len(skills)}) ليها معايير إنجاز.")
        return 0

    if action == "show":
        if not name:
            print("الصيغة: run.py skill show <اسم>")
            return 2
        skill = get_skill(settings, name)
        if skill is None:
            print(f"مفيش مهارة اسمها {name}")
            return 1
        print(f"# {skill.title}\n({skill.source})\n")
        print(skill.body)
        return 0
    skills = load_skills(settings)
    if not skills:
        print("مفيش مهارات. حط ملفات .md في skills/ أو data/personal/skills/")
        return 0
    for skill in skills:
        print(f"- {skill.name} [{skill.source}]: {skill.title} — {skill.when}")
    return 0


def cmd_web(settings, host: str = "0.0.0.0", port: int = 8000) -> int:
    """سيرفر ويب صغير: نفس كيك في متصفح الموبايل."""
    import socket

    from .web import serve

    httpd = serve(settings, host=host, port=port)
    real_port = httpd.server_address[1]
    print(f"كيك شغال على: http://localhost:{real_port}")
    try:
        lan = socket.gethostbyname(socket.gethostname())
        print(f"من الموبايل على نفس الشبكة: http://{lan}:{real_port}")
    except OSError:
        pass
    print("اقفله بـ Ctrl+C")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nاتقفل.")
    finally:
        httpd.server_close()
    return 0


def cmd_bot(settings) -> int:
    from .telegram_bot import run_bot

    run_bot(settings)
    return 0


def cmd_jobs(settings, remove: str | None = None) -> int:
    from .scheduler import JobScheduler, format_jobs

    scheduler = JobScheduler(settings)
    if remove:
        print("اتقفل" if scheduler.remove(remove) else "مفيش جوب بالرقم ده")
        return 0
    print(format_jobs(scheduler.list()))
    return 0


def cmd_memory(settings, query: str | None = None) -> int:
    from .memory import MemoryStore

    memory = MemoryStore(settings.memory_dir)
    memory.init()
    if query:
        hits = memory.recall(query)
        if not hits:
            print("مفيش نتايج.")
        for hit in hits:
            print(f"### {hit['file']}\n{hit['excerpt']}\n")
    else:
        print(memory.index_text())
        print("\n-- آخر commits --")
        print(memory.git_log())
    return 0


def cmd_google_login(settings) -> int:
    from .google_auth import GoogleAuthError, authorize

    try:
        print(authorize(settings))
    except GoogleAuthError as exc:
        print(f"مش هينفع: {exc}")
        return 2
    return 0


def cmd_google_status(settings) -> int:
    from .google_auth import status

    print(status(settings))
    return 0


def cmd_pending(settings) -> int:
    from .approvals import format_pending
    from .db import Database

    db = Database(settings.db_path)
    db.init()
    print(format_pending(db.list_pending()))
    return 0


def cmd_confirm(settings, pending_id: str) -> int:
    from .agent_factory import build_deps
    from .approvals import execute_pending

    deps = build_deps(settings, with_scheduler=False)
    ok, message = execute_pending(settings, deps.db, pending_id, deps.google)
    print(("اتعمل. " if ok else "مش هينفع. ") + message)
    return 0 if ok else 1


def cmd_cancel(settings, pending_id: str) -> int:
    from .approvals import cancel_pending
    from .db import Database

    db = Database(settings.db_path)
    db.init()
    ok, message = cancel_pending(db, pending_id)
    print(message)
    return 0 if ok else 1


def cmd_models(settings) -> int:
    from .db import Database
    from .runner import format_stats, format_turns

    db = Database(settings.db_path)
    db.init()
    print("آخر الردود:\n" + format_turns(db.recent_turns(limit=20)))
    print("\nالإحصائيات:\n" + format_stats(db.model_stats()))
    return 0


def cmd_routes(settings) -> int:
    from .router import Router

    router = Router(settings)
    print(router.table())
    return 0


def cmd_self(settings) -> int:
    from .agent_factory import identity_version
    from .self_model import SelfModel

    model = SelfModel(settings.self_dir)
    model.init()
    print(f"(شخصية كيك: نسخة {identity_version(settings)})")
    print(model.read())
    print("-- آخر تغييرات --")
    print(model.history())
    stats = model.stats()
    print(f"\nسطور: {stats['entries']} | مراجعات: {stats['reviews']}")
    return 0


def cmd_promises(settings, status: str = "open") -> int:
    from .db import Database
    from .promises import PromiseLedger

    db = Database(settings.db_path)
    db.init()
    ledger = PromiseLedger(db, settings)
    print(ledger.format(status=status))
    stats = ledger.stats()
    print(
        f"\nمفتوحة {stats.get('open', 0)} | اتنفذت {stats.get('done', 0)} | "
        f"اتلغت {stats.get('dropped', 0)}"
    )
    return 0


def cmd_promise_done(settings, promise_id: str) -> int:
    from .db import Database
    from .promises import PromiseLedger

    db = Database(settings.db_path)
    db.init()
    ok, message = PromiseLedger(db, settings).done(promise_id)
    print(message)
    return 0 if ok else 1


def cmd_promise_drop(settings, promise_id: str, reason: str) -> int:
    from .db import Database
    from .promises import PromiseLedger
    from .self_model import SelfModel

    db = Database(settings.db_path)
    db.init()
    model = SelfModel(settings.self_dir)
    ok, message = PromiseLedger(db, settings).drop(promise_id, reason, model)
    print(message)
    return 0 if ok else 1


def cmd_review(settings) -> int:
    from .scheduler import fire_weekly_review

    if fire_weekly_review(str(settings.db_path), ""):
        print("المراجعة اتحطت في صندوق الوارد. لو البوت شغال هتوصلك، أو شغّل run.py chat.")
        return 0
    print("مفيش شات مظبوط (OWNER_TELEGRAM_ID فاضي).")
    return 1


def cmd_video_summary(settings, source: str, title: str = "") -> int:
    from .video_summary import summarize

    ok, message = summarize(settings, source, title)
    print(message)
    return 0 if ok else 1


def cmd_meet(settings, url: str, minutes: int = 60) -> int:
    from .meetings import ANNOUNCEMENT, MeetingBot, PLATFORM_NOTES, detect_platform, looks_like_meeting_url

    if not looks_like_meeting_url(url):
        print("اللينك ده مش لينك اجتماع أعرفه (Google Meet / Zoom / Teams).")
        return 1
    platform = detect_platform(url)
    print(f"المنصة: {platform}")
    print(f"اللي بيحصل مع البوت عليها: {PLATFORM_NOTES.get(platform, '')}")
    print(f"\nأول ما أدخل هقول في الشات:\n  {ANNOUNCEMENT}\n")
    try:
        answer = input("أدخل وأسجل؟ (yes/no): ").strip().lower()
    except EOFError:
        answer = ""
    if answer not in {"yes", "y", "ايوه", "أيوه"}:
        print("مادخلتش.")
        return 1
    bot = MeetingBot(settings)
    ok, message = bot.join(url, minutes=minutes)
    print(message)
    return 0 if ok else 1


def cmd_meetings(settings) -> int:
    from .meetings import MeetingStore, format_status

    store = MeetingStore(settings.data_dir / "meetings")
    records = store.list()
    if not records:
        print("مفيش اجتماعات متسجلة.")
        return 0
    for record in records:
        print(format_status(record))
        print("-")
    return 0


def cmd_meeting_report(settings, meeting_id: str = "") -> int:
    from .meetings import MeetingBot

    ok, message = MeetingBot(settings).finish(meeting_id)
    print(message)
    return 0 if ok else 1


def cmd_scout(settings, topic: str = "") -> int:
    from .scout import Scout

    scout = Scout(settings)
    clean = (topic or "").strip()
    if clean:
        print(scout.research(clean))
        return 0
    ok, text = scout.run()
    print(text)
    if ok:
        print(f"\n(التقرير اتحفظ في {scout.save_report(text)})")
    return 0 if ok else 1


def cmd_completion(settings) -> int:
    """آخر فحوص معايير الإنجاز + الحصيلة."""
    from .completion import CompletionLog, completions_path

    log = CompletionLog(completions_path(settings))
    rows = log.recent(10)
    if not rows:
        print("مفيش فحوص معايير إنجاز لسه. أول ما كيك يشتغل على مهارة هيظهر هنا.")
        return 0
    for row in rows:
        state = "تمام" if row.get("ok") else f"{row.get('failed', 0)} مش متحقق"
        print(f"- {row.get('ts', '')} | {row.get('skill', '')} | {state}")
        for entry in row.get("entries", []):
            if entry.get("met"):
                continue
            print(f"    ✘ {entry.get('index')}. {entry.get('criterion')} — {entry.get('evidence')}")
    stats = log.stats()
    print(f"\nالمجموع: {stats['total']} فحص، منها {stats['failed']} فيه معيار مش متحقق")
    return 0


def cmd_quality(settings) -> int:
    """تجربة فحص الشكل: نص قالبي ونص مخصوص، وتشوف الفرق."""
    from .quality import QualityGuard, quality_path

    guard = QualityGuard(quality_path(settings))
    templated = (
        "في هذا المقال سوف نتحدث عن أهمية الذكاء الاصطناعي. "
        "الذكاء الاصطناعي مهم جدا في عالم اليوم. "
        "الذكاء الاصطناعي يساعد الشركات على النمو. "
        "الذكاء الاصطناعي يوفر الوقت والجهد. "
        "في الختام، الذكاء الاصطناعي مفيد للجميع."
    )
    concrete = (
        "الفكرة اللي عندك (تسجيل صوتي 6 ثواني ← تفريغ ← رد) اشتغلت على الجهاز ده "
        "بـ faster-whisper مش بالـ API. الملف اتحفظ في data/voice/mic-20261213.wav "
        "وحجمه 187 كيلوبايت، والتفريغ طلع 14 كلمة بالمصري زي ما اتقالت."
    )
    for label, sample in (("نص قالبي", templated), ("نص مخصوص", concrete)):
        issues = guard.check(sample)
        print(f"\n== {label} ==")
        print(sample)
        print("النتيجة: " + ("عدّى" if not issues else ""))
        for issue in issues:
            print(f"  - {issue}")
    return 0


def cmd_camera(settings, question: str = "") -> int:
    from .agent_factory import build_deps

    deps = build_deps(settings, with_scheduler=False)
    camera = deps.camera
    if camera is None:
        print("الكاميرا مش متاحة.")
        return 1
    path, message = camera.capture()
    if path is None:
        print(message)
        return 1
    print(f"{message}: {path}")
    if question.strip():
        ok, answer = deps.vision.ask(path, question)
        print(("كيك: " if ok else "مش قادر: ") + answer)
        return 0 if ok else 1
    return 0


def cmd_vision(settings, path: str, question: str = "") -> int:
    from .vision import VisionEngine

    ok, answer = VisionEngine(settings).ask(Path(path), question)
    print(("كيك: " if ok else "مش قادر: ") + answer)
    return 0 if ok else 1


def cmd_video(settings, out_name: str = "") -> int:
    from .video import make_video

    workspace = settings.workspace_dir
    images = sorted((workspace / "images").glob("*.png")) if (workspace / "images").exists() else []
    slides = [
        {"text": "كيك — تجربة فيديو", "seconds": 2},
        {"text": "صور ونص بيتجمعوا بـ ffmpeg، من غير أي مزود مدفوع.", "seconds": 3},
    ]
    if images:
        slides.append({"image": str(images[0]), "seconds": 3})
    target = workspace / "videos" / (out_name or "demo.mp4")
    ok, message = make_video(settings, slides, target)
    print(message)
    return 0 if ok else 1


def cmd_talk(settings, seconds: float = 6.0) -> int:
    from .agent_factory import build_agent, build_deps
    from .router import Router, RouterError
    from .runner import finish_answer, run_turn
    from .voice_chat import Microphone, mic_available, play, speak, transcribe

    ok, why = mic_available()
    if not ok:
        print(why)
        return 1

    deps = build_deps(settings)
    if deps.scheduler:
        deps.scheduler.start()
    agent = build_agent(settings)  # الوكيل الكامل: أساس، وبيتبدل لو السؤال بسيط
    router = Router(settings)
    mic = Microphone(settings.data_dir / "voice")
    history: list = []

    print("وضع الكلام. دوس Enter تسجل، وEnter تاني تخلص. 'خروج' عشان تطلع.")
    try:
        while True:
            try:
                command = input("\n[Enter] اسجل، أو 'خروج': ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if command in {"خروج", "exit", "quit"}:
                break

            path, message = mic.record(seconds)
            if path is None:
                print(message)
                continue
            print(message + "، بفرّغ...")
            text, note = transcribe(path, settings)
            if not text:
                print(note)
                continue
            print(f"انت: {text}")

            try:
                turn = run_turn(agent, deps, router, "local-voice", text, history=history)
            except RouterError as exc:
                print(f"مش قادر أرد: {exc}")
                continue
            history = list(turn.messages)[-settings.max_history_messages :]
            print(f"كيك: {finish_answer(turn.output, turn, settings)}")

            note_path, voice_note = speak(turn.output, settings)
            if note_path is None:
                print(f"(الصوت: {voice_note})")
            else:
                played, play_note = play(note_path, settings)
                if not played:
                    print(f"(الصوت: {play_note})")
    finally:
        if deps.scheduler:
            deps.scheduler.shutdown()
    return 0


def cmd_voice_test(settings, text: str) -> int:
    from dataclasses import replace

    from .voice import make_voice_note

    active = replace(settings, voice_replies=True)
    note, message = make_voice_note(text or "تجربة صوت من الوكيل.", active)
    if note is None:
        print(f"مش هينفع: {message}")
        return 1
    print(f"تمام: {note} ({note.stat().st_size} بايت) - {message}")
    return 0


def main(argv: list[str] | None = None) -> int:
    _utf8_stdout()
    parser = argparse.ArgumentParser(
        prog="run.py",
        description="كيك (Kik) - وكيل شخصي",
    )
    parser.add_argument(
        "--model", help="تغيير الموديل للأمر ده بس (مثال: stub أو google:gemini-flash-latest)"
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("doctor", help="فحص الإعداد والمكتبات")
    dry = sub.add_parser("dryrun", help="تجربة كاملة بموديل وهمي من غير مفاتيح")
    dry.add_argument("--smoke", action="store_true", help="نسخة سريعة صامتة")
    sub.add_parser("chat", help="شات في التيرمنال")
    web_parser = sub.add_parser("web", help="شات في متصفح الموبايل")
    web_parser.add_argument("--host", default="0.0.0.0")
    web_parser.add_argument("--port", type=int, default=8000)
    design_parser = sub.add_parser("design", help="DESIGN.md: show أو check أو path")
    design_parser.add_argument("action", nargs="?", default="show")
    skill_parser = sub.add_parser("skill", help="المهارات: list أو show <اسم> أو check")
    skill_parser.add_argument("action", nargs="?", default="list")
    skill_parser.add_argument("name", nargs="?")
    sub.add_parser("completion", help="معايير الإنجاز: آخر الفحوص والحصيلة")
    notify_parser = sub.add_parser("notify", help="ابعت رسالة لنفسك على تليجرام")
    notify_parser.add_argument("text", nargs="+")
    crew_parser = sub.add_parser("crew", help="فريق: باحث ← كاتب ← مراجع")
    crew_parser.add_argument("task", nargs="+")
    sub.add_parser("followup", help="المتابعات المفتوحة (أسئلة مستنية رد)")
    sources_parser = sub.add_parser("sources", help="قراءة مصادر: لينكات أو ملفات تتحول معرفة")
    sources_parser.add_argument("action", nargs="?", default="")
    sources_parser.add_argument("rest", nargs="*")
    sources_parser.add_argument("--from-file", default="", help="ملف فيه لينك في كل سطر")
    learn_parser = sub.add_parser("learn", help="التعلّم: موضوع جديد / list / approve / reject")
    learn_parser.add_argument("action", nargs="?", default="list")
    learn_parser.add_argument("rest", nargs="*")
    improve_parser = sub.add_parser("improve", help="تطوير النفس: اقتراح تعديل + بوابة اختبارات")
    improve_parser.add_argument("action", nargs="?", default="goal")
    improve_parser.add_argument("rest", nargs="*")
    sub.add_parser("bot", help="تشغيل بوت تليجرام")
    jobs = sub.add_parser("jobs", help="عرض/قفل الجوبات")
    jobs.add_argument("--remove", help="رقم الجوب اللي تقفله")
    mem = sub.add_parser("memory", help="عرض الذاكرة أو البحث فيها")
    mem.add_argument("query", nargs="?", help="كلمة البحث")

    sub.add_parser("google-login", help="تسجيل الدخول لجوجل مرة واحدة")
    sub.add_parser("google-status", help="حالة ربط جوجل")
    sub.add_parser("pending", help="الإجراءات المستنية موافقة")
    conf = sub.add_parser("confirm", help="يوافق وينفّذ إجراء")
    conf.add_argument("pending_id", help="رقم الإجراء act-xxxxxxxx")
    canc = sub.add_parser("cancel", help="يلغي إجراء")
    canc.add_argument("pending_id", help="رقم الإجراء act-xxxxxxxx")
    sub.add_parser("models", help="مين رد على كل دور وإحصائيات الموديلات")
    sub.add_parser("self", help="ملف كيك عن نفسه + نسخة الشخصية")
    pr = sub.add_parser("promises", help="الوعود")
    pr.add_argument("--status", default="open", help="open / done / dropped / all")
    pd = sub.add_parser("promise-done", help="اقفل وعد")
    pd.add_argument("promise_id")
    pdr = sub.add_parser("promise-drop", help="الغي وعد (بسبب)")
    pdr.add_argument("promise_id")
    pdr.add_argument("reason")
    sub.add_parser("review", help="اكتب مراجعة الأسبوع دلوقتي")
    sub.add_parser("routes", help="توزيع الموديلات على المهام")
    vs = sub.add_parser("video-summary", help="تفريغ فيديو وملخص بأوقات (محلي)")
    vs.add_argument("source")
    vs.add_argument("--title", default="")
    mt = sub.add_parser("meet", help="دخول اجتماع وتسجيله (بيسألك قبل الدخول)")
    mt.add_argument("url")
    mt.add_argument("--minutes", type=int, default=60)
    sub.add_parser("meetings", help="الاجتماعات المتسجلة")
    mr = sub.add_parser("meeting-report", help="تفريغ وملخص اجتماع")
    mr.add_argument("meeting_id", nargs="?", default="")
    sc = sub.add_parser("scout", help="كشّاف المصادر (GitHub + توثيق رسمي + PyPI + npm + HF)")
    sc.add_argument("topic", nargs="?", default="")
    sub.add_parser("quality", help="تجربة فحص الشكل (قالب ولا شغل بني آدم)")
    doc = sub.add_parser("doc", help="أسئلة على ملفاتك (PDF/DOCX/نص) محليًا")
    doc.add_argument("action", choices=["add", "ask", "list", "drop"], nargs="?", default="list")
    doc.add_argument("target", nargs="?", default="")
    doc.add_argument("--doc", default="", help="اقصر البحث على ملف واحد بالاسم أو المعرّف")
    sub.add_parser("brief", help="موجز الصبح اللي هيتبعت")
    stp = sub.add_parser("setup", help="تسطيب من أمر واحد: فحص، تثبيت، مفاتيح، خطوات تليجرام")
    stp.add_argument("--yes", action="store_true", help="من غير أسئلة (بالافتراضيات)")
    stp.add_argument("--groups", default="", help="مجموعات اختيارية: embeddings,stt,audio,office,vision")
    tc = sub.add_parser("teach", help="التعليم من الصفر: list / show / done")
    tc.add_argument("action", nargs="?", default="list", choices=["list", "show", "done"])
    tc.add_argument("rest", nargs="*", default=[])
    sub.add_parser("users", help="المستخدمين المسموحين وحالة العزل")
    un = sub.add_parser("undo", help="رجوع: last (آخر تعديل) أو log (السجل)")
    un.add_argument("action", nargs="?", default="last", choices=["last", "log"])
    cp = sub.add_parser("competitor", help="مراقبة المنافسين: list / add / check / remove")
    cp.add_argument("action", nargs="?", default="list", choices=["list", "add", "check", "remove"])
    cp.add_argument("rest", nargs="*", default=[])
    pf = sub.add_parser("profession", help="ملف المهنة: show / set")
    pf.add_argument("action", nargs="?", default="show", choices=["show", "set"])
    pf.add_argument("rest", nargs="*", default=[])
    bk = sub.add_parser("book", help="دفتر الشغل: report / presets / use / sale / expense / stock / metric")
    bk.add_argument("action", nargs="?", default="report")
    bk.add_argument("rest", nargs="*", default=[])
    sp = sub.add_parser("spend", help="سقف الصرف اليومي: report / set / undo")
    sp.add_argument("action", nargs="?", default="report", choices=["report", "set", "undo"])
    sp.add_argument("amount", nargs="?", default="")
    st = sub.add_parser("study", help="المذاكرة: due / add / grade / stats / make")
    st.add_argument("action", nargs="?", default="due", choices=["due", "add", "grade", "stats", "make"])
    st.add_argument("target", nargs="?", default="")
    st.add_argument("grade", nargs="?", default="")
    tt = sub.add_parser("timetable", help="جدول المحاضرات: عرض أو استيراد من ملف")
    tt.add_argument("path", nargs="?", default="", help="ملف نصي فيه سطر لكل محاضرة")
    sub.add_parser("voice-download", help="نزّل صوت Piper العربي (مرة واحدة، بعدها أوفلاين)")
    sub.add_parser("stt-samples", help="التسجيلات الحقيقية المحفوظة للمقارنة")
    cmp_stt = sub.add_parser("stt-compare", help="قارن موديلات التفريغ على تسجيلاتك الحقيقية")
    cmp_stt.add_argument("--models", default="", help="اسمين بفاصلة، مثال: small,nabbra/whisper-medium-egyptian-arabic-ct2")
    cmp_stt.add_argument("--limit", type=int, default=5)
    stt_one = sub.add_parser("stt", help="فرّغ تسجيل صوت وقول الطريقة والتكلفة")
    stt_one.add_argument("path", help="مسار التسجيل")
    stt_one.add_argument(
        "--backend",
        default="",
        choices=["", "auto", "provider", "local", "openai", "model"],
        help="تجبر مسار معين بدل STT_BACKEND",
    )
    usage = sub.add_parser("stt-usage", help="كام دقيقة صوت اترفّغت وكام كلّفت")
    usage.add_argument("--days", type=int, default=30)
    off = sub.add_parser("offline", help="إيه اللي شغال من غير نت، وإيه المستني في الطابور")
    off.add_argument("--drain", action="store_true", help="نفّذ اللي في الطابور دلوقتي")
    cam = sub.add_parser("camera", help="صورة من الكاميرا (وسؤال عليها لو حبيت)")
    cam.add_argument("question", nargs="?", default="")
    vis = sub.add_parser("vision", help="اسأل عن صورة موجودة")
    vis.add_argument("path")
    vis.add_argument("question", nargs="?", default="")
    vid = sub.add_parser("video", help="تجربة بناء فيديو بـ ffmpeg")
    vid.add_argument("--out", default="")
    talk = sub.add_parser("talk", help="وضع الكلام: ميك + رد صوتي")
    talk.add_argument("--seconds", type=float, default=6.0)
    vt = sub.add_parser("voice-test", help="تجربة الرد الصوتي")
    vt.add_argument("text", nargs="?", help="النص اللي يتقال")

    args = parser.parse_args(argv)

    from .config import ConfigError, load_settings

    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"إعداد ناقص: {exc}")
        return 2

    if args.model:
        from dataclasses import replace

        settings = replace(settings, model=args.model)

    if args.command == "doctor":
        return cmd_doctor(settings)
    if args.command == "dryrun":
        return cmd_dryrun(settings, smoke_only=args.smoke)
    if args.command == "chat":
        return cmd_chat(settings)
    if args.command == "improve":
        return cmd_improve(settings, args.action, args.rest)
    if args.command == "learn":
        return cmd_learn(settings, args.action, args.rest)
    if args.command == "sources":
        return cmd_sources(settings, args.action, args.rest, from_file=args.from_file)
    if args.command == "followup":
        return cmd_followup(settings)
    if args.command == "notify":
        return cmd_notify(settings, " ".join(args.text))
    if args.command == "crew":
        return cmd_crew(settings, " ".join(args.task))
    if args.command == "design":
        return cmd_design(settings, args.action)
    if args.command == "skill":
        return cmd_skill(settings, args.action, args.name)
    if args.command == "completion":
        return cmd_completion(settings)
    if args.command == "web":
        return cmd_web(settings, args.host, args.port)
    if args.command == "bot":
        try:
            return cmd_bot(settings)
        except ConfigError as exc:
            print(f"إعداد ناقص: {exc}")
            return 2
    if args.command == "jobs":
        return cmd_jobs(settings, remove=args.remove)
    if args.command == "memory":
        return cmd_memory(settings, query=args.query)
    if args.command == "google-login":
        return cmd_google_login(settings)
    if args.command == "google-status":
        return cmd_google_status(settings)
    if args.command == "pending":
        return cmd_pending(settings)
    if args.command == "confirm":
        return cmd_confirm(settings, args.pending_id)
    if args.command == "cancel":
        return cmd_cancel(settings, args.pending_id)
    if args.command == "models":
        return cmd_models(settings)
    if args.command == "self":
        return cmd_self(settings)
    if args.command == "promises":
        return cmd_promises(settings, status=args.status)
    if args.command == "promise-done":
        return cmd_promise_done(settings, args.promise_id)
    if args.command == "promise-drop":
        return cmd_promise_drop(settings, args.promise_id, args.reason)
    if args.command == "review":
        return cmd_review(settings)
    if args.command == "routes":
        return cmd_routes(settings)
    if args.command == "video-summary":
        return cmd_video_summary(settings, args.source, args.title)
    if args.command == "meet":
        return cmd_meet(settings, args.url, args.minutes)
    if args.command == "meetings":
        return cmd_meetings(settings)
    if args.command == "meeting-report":
        return cmd_meeting_report(settings, args.meeting_id)
    if args.command == "scout":
        return cmd_scout(settings, args.topic)
    if args.command == "quality":
        return cmd_quality(settings)
    if args.command == "doc":
        return cmd_doc(settings, args.action, args.target, document=args.doc)
    if args.command == "setup":
        return cmd_setup(settings, assume_yes=args.yes, groups=args.groups)
    if args.command == "teach":
        return cmd_teach(settings, args.action, *args.rest)
    if args.command == "users":
        return cmd_users(settings)
    if args.command == "undo":
        return cmd_undo(settings, args.action)
    if args.command == "competitor":
        return cmd_competitor(settings, args.action, *args.rest)
    if args.command == "profession":
        return cmd_profession(settings, args.action, *args.rest)
    if args.command == "book":
        return cmd_book(settings, args.action, *args.rest)
    if args.command == "spend":
        return cmd_spend(settings, args.action, args.amount)
    if args.command == "study":
        return cmd_study(settings, args.action, args.target, args.grade)
    if args.command == "brief":
        return cmd_brief(settings)
    if args.command == "timetable":
        return cmd_timetable(settings, args.path)
    if args.command == "voice-download":
        return cmd_voice_download(settings)
    if args.command == "stt-samples":
        return cmd_stt_samples(settings)
    if args.command == "stt-compare":
        return cmd_stt_compare(settings, args.models, args.limit)
    if args.command == "offline":
        return cmd_offline(settings, drain=args.drain)
    if args.command == "camera":
        return cmd_camera(settings, args.question)
    if args.command == "vision":
        return cmd_vision(settings, args.path, args.question)
    if args.command == "video":
        return cmd_video(settings, args.out)
    if args.command == "stt":
        return cmd_stt(settings, args.path, args.backend)
    if args.command == "stt-usage":
        return cmd_stt_usage(settings, args.days)
    if args.command == "talk":
        return cmd_talk(settings, args.seconds)
    if args.command == "voice-test":
        return cmd_voice_test(settings, args.text)

    parser.print_help()
    return 0
